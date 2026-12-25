"""History-based budget estimator with confidence intervals and cold-start fallback.

Estimates per (purpose, model, task_type) bucket from observed token usage.
Reservations use the conservative (p90) value; recorded deviations feed back as
`budget.calibration` events. The estimator never adds budget or raises caps.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import BudgetVector

# Cold-start defaults: (input tokens, output tokens) when no history exists.
COLD_START: dict[str, tuple[int, int]] = {
    # Calibrated on the 2026-12-24 real-run task set; still overridden by
    # observed history as soon as any sample exists for the bucket.
    "exploration": (200, 80),
    "execution": (120, 60),
    "update": (300, 120),
    "proactive": (80, 40),
    "rendering": (150, 90),
    "distillation": (400, 160),
}


@dataclass(frozen=True)
class Estimate:
    purpose: str
    model: str
    task_type: str
    tokens_in: int  # conservative (p90) input tokens to reserve
    tokens_out: int  # conservative (p90) output tokens
    ci_low: int  # lower bound of total-token confidence interval
    ci_high: int  # upper bound of total-token confidence interval
    samples: int  # history sample count in this bucket
    cold_start: bool
    method: str = "history"  # history | cold_start | conformal(alpha=...)

    @property
    def total_tokens(self) -> int:
        return self.tokens_in + self.tokens_out

    def budget_vector(self, *, usd_per_1k: float = 0.0, wall_ms: int = 1000) -> BudgetVector:
        """Compute units are token based; usd priced per 1k tokens when configured."""
        return BudgetVector(
            compute_units=float(self.total_tokens),
            wall_ms=int(wall_ms),
            usd=round(self.total_tokens / 1000.0 * usd_per_1k, 6),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "purpose": self.purpose,
            "model": self.model,
            "task_type": self.task_type,
            "tokens_in": self.tokens_in,
            "tokens_out": self.tokens_out,
            "ci_low": self.ci_low,
            "ci_high": self.ci_high,
            "samples": self.samples,
            "cold_start": self.cold_start,
            "method": self.method,
        }


@dataclass(frozen=True)
class CalibrationRecord:
    purpose: str
    model: str
    task_type: str
    estimated_tokens: int
    actual_tokens: int
    deviation: float  # (actual - estimated) / max(actual, 1); negative = under-estimate
    samples_after: int

    def to_event_payload(self, *, lease_id: str = "") -> dict[str, Any]:
        return {
            "purpose": self.purpose,
            "model": self.model,
            "task_type": self.task_type,
            "lease_id": lease_id,
            "estimated_tokens": self.estimated_tokens,
            "actual_tokens": self.actual_tokens,
            "deviation": round(self.deviation, 6),
            "samples": self.samples_after,
        }


def _percentile(values: list[int], q: float) -> int:
    if not values:
        return 0
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    pos = (len(ordered) - 1) * q
    lo = math.floor(pos)
    hi = math.ceil(pos)
    if lo == hi:
        return ordered[lo]
    frac = pos - lo
    return round(ordered[lo] * (1 - frac) + ordered[hi] * frac)


@dataclass
class BudgetEstimator:
    """Per-bucket token estimator backed by append-only observations."""

    conservative_quantile: float = 0.9
    _in: dict[tuple[str, str, str], list[int]] = field(
        default_factory=lambda: defaultdict(list), init=False, repr=False
    )
    _out: dict[tuple[str, str, str], list[int]] = field(
        default_factory=lambda: defaultdict(list), init=False, repr=False
    )
    _calibrations: list[CalibrationRecord] = field(default_factory=list, init=False, repr=False)

    def record_usage(self, *, purpose: str, model: str, task_type: str, tokens_in: int, tokens_out: int) -> None:
        key = (purpose, model, task_type)
        self._in[key].append(max(0, int(tokens_in)))
        self._out[key].append(max(0, int(tokens_out)))

    def samples(self, purpose: str, model: str, task_type: str) -> int:
        return len(self._in.get((purpose, model, task_type), []))

    def estimate(self, *, purpose: str, model: str = "", task_type: str = "default") -> Estimate:
        key = (purpose, model, task_type)
        ins = self._in.get(key, [])
        outs = self._out.get(key, [])
        n = len(ins)
        if n == 0:
            default_in, default_out = COLD_START.get(purpose, (200, 100))
            total = default_in + default_out
            return Estimate(
                purpose=purpose,
                model=model,
                task_type=task_type,
                tokens_in=default_in,
                tokens_out=default_out,
                ci_low=int(total * 0.5),
                ci_high=int(total * 1.5),
                samples=0,
                cold_start=True,
            )
        q = self.conservative_quantile if n >= 3 else 1.0  # small samples: reserve max observed
        p_in = max(1, _percentile(ins, q))
        p_out = max(1, _percentile(outs, q))
        totals = [a + b for a, b in zip(ins, outs, strict=True)]
        return Estimate(
            purpose=purpose,
            model=model,
            task_type=task_type,
            tokens_in=p_in,
            tokens_out=p_out,
            ci_low=_percentile(totals, 0.1),
            ci_high=_percentile(totals, 0.9),
            samples=n,
            cold_start=False,
        )

    def calibrate(
        self,
        *,
        purpose: str,
        model: str,
        task_type: str,
        estimated_tokens: int,
        actual_tokens: int,
    ) -> CalibrationRecord:
        denom = max(int(actual_tokens), 1)
        deviation = (int(actual_tokens) - int(estimated_tokens)) / denom
        record = CalibrationRecord(
            purpose=purpose,
            model=model,
            task_type=task_type,
            estimated_tokens=int(estimated_tokens),
            actual_tokens=int(actual_tokens),
            deviation=deviation,
            samples_after=self.samples(purpose, model, task_type),
        )
        self._calibrations.append(record)
        return record

    def calibrations(self) -> list[CalibrationRecord]:
        return list(self._calibrations)

    def median_abs_deviation(self) -> float:
        if not self._calibrations:
            return 0.0
        values = sorted(abs(c.deviation) for c in self._calibrations)
        mid = len(values) // 2
        if len(values) % 2 == 1:
            return values[mid]
        return (values[mid - 1] + values[mid]) / 2

    def diagnostics(self) -> dict[str, Any]:
        return {
            "buckets": len(self._in),
            "calibrations": len(self._calibrations),
            "median_abs_deviation": round(self.median_abs_deviation(), 6),
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "conservative_quantile": self.conservative_quantile,
            "buckets": {"|".join(key): {"in": list(self._in[key]), "out": list(self._out[key])} for key in self._in},
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> BudgetEstimator:
        estimator = cls(conservative_quantile=float(data.get("conservative_quantile", 0.9)))
        for raw_key, values in (data.get("buckets") or {}).items():
            parts = raw_key.split("|")
            if len(parts) != 3:
                continue
            key = (parts[0], parts[1], parts[2])
            estimator._in[key] = [int(x) for x in values.get("in", [])]
            estimator._out[key] = [int(x) for x in values.get("out", [])]
        return estimator

    def save(self, path: str) -> None:
        import json
        from pathlib import Path

        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------ conformal
    # Split-conformal-style predictive interval (Angelopoulos & Bates 2023,
    # arXiv:2107.07511). With n observations and target mistreatment alpha, the
    # finite-sample quantile level is ceil((n+1)(1-alpha))/n. The interval is
    # symmetric around the observed median of total tokens.
    def conformal_interval(
        self,
        *,
        purpose: str,
        model: str = "",
        task_type: str = "default",
        alpha: float = 0.1,
        min_samples: int = 3,
    ) -> dict[str, Any] | None:
        if not 0.0 < alpha < 1.0:
            raise ValueError("alpha must be within (0, 1)")
        key = (purpose, model, task_type)
        ins = self._in.get(key, [])
        outs = self._out.get(key, [])
        n = len(ins)
        if n < min_samples:
            return None
        totals = [a + b for a, b in zip(ins, outs, strict=True)]
        point = _percentile(totals, 0.5)
        scores = sorted(abs(y - point) for y in totals)
        import math as _math

        level = _math.ceil((n + 1) * (1.0 - alpha)) / n
        level = min(1.0, level)
        q_hat = _percentile(scores, level)
        lower = max(0, point - q_hat)
        upper = point + q_hat
        return {
            "point": point,
            "q_hat": q_hat,
            "lower": lower,
            "upper": upper,
            "alpha": alpha,
            "level": level,
            "samples": n,
        }

    def conformal_estimate(
        self,
        *,
        purpose: str,
        model: str = "",
        task_type: str = "default",
        alpha: float = 0.1,
    ) -> Estimate:
        """Conformal upper bound as the reservation; falls back to `estimate` if cold."""
        interval = self.conformal_interval(purpose=purpose, model=model, task_type=task_type, alpha=alpha)
        if interval is None:
            return self.estimate(purpose=purpose, model=model, task_type=task_type)
        key = (purpose, model, task_type)
        ins = self._in[key]
        outs = self._out[key]
        total_in = max(1, sum(ins))
        total_out = max(1, sum(outs))
        upper = max(1, int(interval["upper"]))
        tokens_in = max(1, round(upper * total_in / (total_in + total_out)))
        tokens_out = max(1, upper - tokens_in)
        return Estimate(
            purpose=purpose,
            model=model,
            task_type=task_type,
            tokens_in=tokens_in,
            tokens_out=tokens_out,
            ci_low=int(interval["lower"]),
            ci_high=upper,
            samples=int(interval["samples"]),
            cold_start=False,
            method=f"conformal(alpha={alpha})",
        )

    @classmethod
    def load(cls, path: str) -> BudgetEstimator:
        import json
        from pathlib import Path

        target = Path(path)
        if not target.exists():
            return cls()
        return cls.from_dict(json.loads(target.read_text(encoding="utf-8")))
