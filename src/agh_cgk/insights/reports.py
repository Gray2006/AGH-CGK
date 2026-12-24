"""P3 insights: cost attribution, expression-quality trends and HTML reports."""

from __future__ import annotations

import html
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from ..events.models import CognitiveEvent

# ---------------------------------------------------------------- cost attribution


@dataclass
class CostAttribution:
    """Aggregate spend (USD, tokens, compute) by purpose / agent / skill / question."""

    events: list[CognitiveEvent]
    _purpose_usd: dict[str, float] = field(default_factory=dict, init=False)
    _purpose_tokens: dict[str, float] = field(default_factory=dict, init=False)
    _agent_usd: dict[str, float] = field(default_factory=dict, init=False)
    _skill_usd: dict[str, float] = field(default_factory=dict, init=False)
    _question_usd: dict[str, float] = field(default_factory=dict, init=False)
    _event_cost: dict[int, float] = field(default_factory=dict, init=False)

    def __post_init__(self) -> None:
        for index, event in enumerate(self.events):
            self._event_cost[index] = self._event_usd(event)
            self._accumulate(event, self._event_cost[index])

    @staticmethod
    def _event_usd(event: CognitiveEvent) -> float:
        payload = event.payload
        if event.event_type == "search.completed":
            return float((payload.get("actual") or {}).get("usd", 0.0) or 0.0)
        if event.event_type == "budget.calibration":
            tokens = int(payload.get("actual_tokens", 0) or 0)
            return tokens / 1000.0 * 0.002
        if event.event_type in ("budget.exceeded",):
            return 0.0
        return 0.0

    @staticmethod
    def _tokens(event: CognitiveEvent) -> float:
        payload = event.payload
        if event.event_type == "budget.calibration":
            return float(payload.get("actual_tokens", 0) or 0)
        if event.event_type == "search.completed":
            return float((payload.get("actual") or {}).get("compute_units", 0) or 0)
        if event.event_type == "reasoning.step":
            return max(1.0, float(payload.get("step_index", 0) + 1))
        return 0.0

    def _accumulate(self, event: CognitiveEvent, usd: float) -> None:
        purpose = event.purpose
        tokens = self._tokens(event)
        self._purpose_usd[purpose] = self._purpose_usd.get(purpose, 0.0) + usd
        self._purpose_tokens[purpose] = self._purpose_tokens.get(purpose, 0.0) + tokens
        self._agent_usd[event.agent_id] = self._agent_usd.get(event.agent_id, 0.0) + usd
        skill_id = event.payload.get("skill_id") or event.payload.get("candidate_ref")
        if skill_id:
            self._skill_usd[str(skill_id)] = self._skill_usd.get(str(skill_id), 0.0) + usd
        question_id = event.payload.get("question_id")
        if question_id:
            self._question_usd[str(question_id)] = self._question_usd.get(str(question_id), 0.0) + usd

    def by_purpose(self) -> dict[str, dict[str, float]]:
        return {
            purpose: {"usd": round(self._purpose_usd[purpose], 6), "tokens": round(self._purpose_tokens[purpose], 2)}
            for purpose in sorted(self._purpose_usd)
        }

    def by_agent(self) -> dict[str, float]:
        return {k: round(v, 6) for k, v in sorted(self._agent_usd.items())}

    def by_skill(self) -> dict[str, float]:
        return {k: round(v, 6) for k, v in sorted(self._skill_usd.items())}

    def by_question(self) -> dict[str, float]:
        return {k: round(v, 6) for k, v in sorted(self._question_usd.items())}

    def summary(self) -> dict[str, Any]:
        return {
            "total_usd": round(sum(self._purpose_usd.values()), 6),
            "by_purpose": self.by_purpose(),
            "by_agent": self.by_agent(),
            "by_skill": self.by_skill(),
            "by_question": self.by_question(),
            "events": len(self.events),
        }


def cost_attribution(events: list[CognitiveEvent]) -> CostAttribution:
    return CostAttribution(events=events)


# ---------------------------------------------------------------- quality trends


@dataclass
class QualityInsights:
    """Expression-quality trend from diversity checks and style flags."""

    events: list[CognitiveEvent]

    def weekly(self) -> dict[str, dict[str, float]]:
        buckets: dict[str, dict[str, float]] = defaultdict(
            lambda: {"sycophancy": 0, "performative_depth": 0, "diversity_avg": 0.0, "diversity_n": 0}
        )
        for event in self.events:
            week = _week_key(event.created_at)
            bucket = buckets[week]
            if event.event_type == "sycophancy.flagged":
                bucket["sycophancy"] += 1
            elif event.event_type == "performative_depth.flagged":
                bucket["performative_depth"] += 1
            elif event.event_type == "skill.verified":
                metrics = event.payload.get("metrics") or {}
                if "entropy_rate" in metrics:
                    bucket["diversity_avg"] += float(metrics["entropy_rate"])
                    bucket["diversity_n"] += 1
        out: dict[str, dict[str, float]] = {}
        for week in sorted(buckets):
            bucket = buckets[week]
            avg = bucket["diversity_avg"] / bucket["diversity_n"] if bucket["diversity_n"] else 0.0
            out[week] = {
                "sycophancy_flags": bucket["sycophancy"],
                "performative_depth_flags": bucket["performative_depth"],
                "diversity_entropy_avg": round(avg, 4),
                "diversity_checks": bucket["diversity_n"],
            }
        return out

    def by_skill_version(self) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = defaultdict(
            lambda: {"verified": 0, "promoted": 0, "rolled_back": 0, "diversity": []}
        )
        for event in self.events:
            if event.event_type == "skill.verified":
                key = f"{event.payload['skill_id']}@{event.payload['version']}"
                out[key]["verified"] += 1
                metrics = event.payload.get("metrics") or {}
                if "entropy_rate" in metrics:
                    out[key]["diversity"].append(float(metrics["entropy_rate"]))
            elif event.event_type == "skill.promoted":
                key = f"{event.payload['skill_id']}@{event.payload['version']}"
                out[key]["promoted"] += 1
            elif event.event_type == "skill.rolled_back":
                key = f"{event.payload['skill_id']}@{event.payload['from_version']}"
                out[key]["rolled_back"] += 1
        return {
            k: ({**v, "diversity": round(sum(v["diversity"]) / len(v["diversity"]), 4) if v["diversity"] else 0.0})
            for k, v in out.items()
        }

    def summary(self) -> dict[str, Any]:
        return {
            "weekly": self.weekly(),
            "by_skill_version": self.by_skill_version(),
            "sycophancy_total": sum(1 for e in self.events if e.event_type == "sycophancy.flagged"),
            "performative_depth_total": sum(1 for e in self.events if e.event_type == "performative_depth.flagged"),
        }


def quality_insights(events: list[CognitiveEvent]) -> QualityInsights:
    return QualityInsights(events=events)


def _week_key(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso)
        year, week, _ = dt.isocalendar()
        return f"{year}-W{week:02d}"
    except Exception:
        return "unknown"


# ---------------------------------------------------------------- HTML report


def render_audit_html(bundle: dict[str, Any], *, title: str = "AGH-CGK Audit Report") -> str:
    """Render a self-contained, redaction-safe HTML audit report."""
    events = bundle.get("events", [])
    counts: dict[str, int] = {}
    for event in events:
        counts[event.get("event_type", "?")] = counts.get(event.get("event_type", "?"), 0) + 1
    rows = []
    for event in events:
        payload = event.get("payload", {})
        if isinstance(payload, dict):
            summary = {
                k: ("[REDACTED]" if v == {"redacted": True} or k in ("content", "text", "question", "summary") else v)
                for k, v in payload.items()
            }
        else:
            summary = payload
        rows.append(
            "<tr><td>{}</td><td>{}</td><td>{}</td><td><code>{}</code></td></tr>".format(
                html.escape(str(event.get("created_at", ""))),
                html.escape(str(event.get("event_type", ""))),
                html.escape(str(event.get("purpose", ""))),
                html.escape(json.dumps(summary, ensure_ascii=False)[:400]),
            )
        )
    count_rows = "".join(f"<tr><td>{html.escape(k)}</td><td>{v}</td></tr>" for k, v in sorted(counts.items()))
    return "\n".join(
        [
            "<!doctype html>",
            '<html lang="en"><head><meta charset="utf-8">',
            f"<title>{html.escape(title)}</title>",
            "<style>"
            "body{font-family:system-ui,sans-serif;margin:2rem;color:#1f2937}"
            "table{border-collapse:collapse;width:100%;margin-bottom:2rem}"
            "th,td{border:1px solid #d1d5db;padding:6px 8px;text-align:left;font-size:13px}"
            "th{background:#f3f4f6}code{font-size:12px}details{margin-bottom:1rem}"
            ".ok{color:#15803d}.warn{color:#b45309}"
            "</style>",
            "</head><body>",
            f"<h1>{html.escape(title)}</h1>",
            f"<p>schema: <code>{html.escape(str(bundle.get('bundle_schema', '-')))}</code>"
            f" · redacted: <b>{html.escape(str(bundle.get('redacted', False)))}</b>"
            f" · events: <b>{len(events)}</b>"
            f" · head: <code>{html.escape(str(bundle.get('head', '')))[:24]}</code></p>",
            "<h2>Event counts</h2><table><tr><th>event_type</th><th>count</th></tr>" + count_rows + "</table>",
            "<h2>Timeline</h2><table><tr><th>created_at</th><th>event_type</th><th>purpose</th><th>payload</th></tr>"
            + "".join(rows)
            + "</table>",
            "</body></html>",
        ]
    )


def write_audit_html(bundle: dict[str, Any], out: str | Path, *, title: str = "AGH-CGK Audit Report") -> Path:
    path = Path(out)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_audit_html(bundle, title=title), encoding="utf-8")
    return path
