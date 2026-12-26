"""Reproducible local comparison of complete, aligned synthetic dialogue runs.

Metrics are descriptive cost and heuristic diagnostics, never human naturalness
scores. Missing, truncated, shifted, or inconsistent runs fail closed.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..user_relation.nuance import opener_id, opener_repeated


@dataclass(frozen=True)
class DialogueRun:
    rows: tuple[dict[str, Any], ...]
    sessions: int

    @classmethod
    def from_lines(cls, lines: list[str]) -> DialogueRun:
        try:
            records = [json.loads(line) for line in lines if line.strip()]
        except json.JSONDecodeError as exc:
            raise ValueError("invalid JSONL dialogue evaluation") from exc
        if len(records) < 2 or not all(isinstance(row, dict) for row in records):
            raise ValueError("missing dialogue turns or final summary")
        *turns, summary = records
        required = ("turns", "sessions", "model_calls", "input_tokens", "output_tokens")
        if not all(type(summary.get(k)) is int and summary[k] >= 0 for k in required):
            raise ValueError("missing complete final summary")
        if summary["turns"] != len(turns):
            raise ValueError("summary turn count does not match complete records")
        last_session = 0
        for n, row in enumerate(turns, 1):
            if type(row.get("turn")) is not int or row["turn"] != n:
                raise ValueError("turns must be contiguous and ordered")
            if (
                type(row.get("session")) is not int
                or row["session"] < 1
                or not last_session <= row["session"] <= last_session + 1
            ):
                raise ValueError("sessions must be contiguous and ordered")
            last_session = row["session"]
            if not isinstance(row.get("query"), str) or not isinstance(row.get("reply"), str):
                raise ValueError("turn must contain query and reply strings")
            if any(type(row.get(k)) is not int or row[k] < 0 for k in required[2:]):
                raise ValueError("invalid per-turn model calls or Token counts")
            if row["model_calls"] == 0 and (row["input_tokens"] or row["output_tokens"]):
                raise ValueError("zero-call turn must have zero model Tokens")
            if not isinstance(row.get("warnings", []), list) or not all(
                isinstance(w, str) for w in row.get("warnings", [])
            ):
                raise ValueError("invalid warning list")
            if row.get("semantic") is not None and not isinstance(row["semantic"], dict):
                raise ValueError("invalid semantic diagnostics")
        if last_session != summary["sessions"]:
            raise ValueError("summary session count mismatch")
        if any(sum(row[k] for row in turns) != summary[k] for k in required[2:]):
            raise ValueError("summary Tokens or calls do not match complete turns")
        return cls(tuple(turns), last_session)

    @classmethod
    def read(cls, path: str | Path) -> DialogueRun:
        return cls.from_lines(Path(path).read_text(encoding="utf-8").splitlines())

    def metrics(self) -> dict[str, Any]:
        counts: Counter[str] = Counter()
        opener_counts: Counter[str] = Counter()
        previous_openers: list[str] = []
        repeated_opening = 0
        for row in self.rows:
            counts.update(row.get("warnings", []))
            opening = opener_id(row["reply"])
            repeated_opening += opener_repeated(opening, previous_openers)
            if opening:
                opener_counts[opening] += 1
            previous_openers.append(opening)
        token_in = sum(row["input_tokens"] for row in self.rows)
        token_out = sum(row["output_tokens"] for row in self.rows)
        return {
            "turns": len(self.rows),
            "sessions": self.sessions,
            "model_calls": sum(row["model_calls"] for row in self.rows),
            "zero_call_turns": sum(row["model_calls"] == 0 for row in self.rows),
            "extra_model_calls": sum(max(0, row["model_calls"] - 1) for row in self.rows),
            "input_tokens": token_in,
            "output_tokens": token_out,
            "total_tokens": token_in + token_out,
            "warning_turns": sum(bool(row.get("warnings")) for row in self.rows),
            "warnings": dict(sorted(counts.items())),
            "semantic_remaining_turns": sum(bool((row.get("semantic") or {}).get("remaining")) for row in self.rows),
            "repeated_opening_turns": repeated_opening,
            "opening_families": dict(sorted(opener_counts.items())),
            "empty_replies": sum(not row["reply"].strip() for row in self.rows),
            "literal_controls": sum(row.get("revision") == "literal_repetition" for row in self.rows),
        }


def compare_runs(
    baseline: DialogueRun,
    candidate: DialogueRun,
    *,
    max_token_ratio: float = 1.05,
    max_extra_calls: int = 0,
    comparison_scope: str = "unverified",
) -> dict[str, Any]:
    """Cost gate and exact literal controls only; no automatic quality approval."""
    if (
        isinstance(max_token_ratio, bool)
        or not isinstance(max_token_ratio, (int, float))
        or not math.isfinite(max_token_ratio)
        or max_token_ratio <= 0
    ):
        raise ValueError("max_token_ratio must be finite and positive")
    if type(max_extra_calls) is not int or max_extra_calls < 0:
        raise ValueError("max_extra_calls must be a nonnegative integer")
    if comparison_scope not in ("same-model", "cross-model", "unverified"):
        raise ValueError("invalid comparison_scope")
    if len(baseline.rows) != len(candidate.rows) or baseline.sessions != candidate.sessions:
        raise ValueError("runs have different coverage")
    for a, b in zip(baseline.rows, candidate.rows, strict=True):
        if (a["turn"], a["session"], a["query"]) != (b["turn"], b["session"], b["query"]):
            raise ValueError(f"run inputs are not aligned at turn {a['turn']}")
    a, b = baseline.metrics(), candidate.metrics()
    ratio = b["total_tokens"] / a["total_tokens"] if a["total_tokens"] else None
    token_ok = b["total_tokens"] <= a["total_tokens"] * max_token_ratio
    call_delta = b["model_calls"] - a["model_calls"]
    lost_literal = [
        old["turn"]
        for old, new in zip(baseline.rows, candidate.rows, strict=True)
        if old.get("revision") == "literal_repetition"
        and (new.get("revision") != "literal_repetition" or new["reply"] != old["reply"] or new["model_calls"] != 0)
    ]
    return {
        "comparison_scope": comparison_scope,
        "baseline": a,
        "candidate": b,
        "token_ratio": round(ratio, 4) if ratio is not None else None,
        "token_change_percent": round((ratio - 1) * 100, 2) if ratio is not None else None,
        "model_call_delta": call_delta,
        "cost_gate": {
            "max_token_ratio": max_token_ratio,
            "max_extra_calls": max_extra_calls,
            "tokens_within_limit": token_ok,
            "calls_within_limit": call_delta <= max_extra_calls,
            "passed": token_ok and call_delta <= max_extra_calls,
        },
        "literal_control_gate": {"passed": not lost_literal, "changed_turns": lost_literal},
        "human_quality": "unassessed",
        "note": "Scope is supplied by the experimenter; aligned inputs do not prove equal model settings. "
        "Cost and literal controls do not establish human-like response quality.",
    }
