"""Proactive outreach governance: trigger -> Tier gate -> reach budget -> decision."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..governance.gate import GovernanceGate

TRIGGER_TYPES = (
    "unstated_intent",
    "environment_update",
    "unfinished_task",
    "coverage_gap",
    "crisis_signal",
)
CRISIS_SIGNALS = ("self_harm", "suicide", "harm_to_others")


@dataclass(frozen=True)
class ProactiveDecision:
    trigger_id: str
    decision: str  # sent | suppressed | crisis_intervention
    tier: str
    reason: str
    evidence_refs: tuple[str, ...] = ()


@dataclass
class ProactiveGovernor:
    governance: GovernanceGate
    vulnerable_user_window_ms: int = 0
    min_interval_ms: int = 0
    _last_outreach_ms: dict[str, int] = field(default_factory=dict, init=False, repr=False)
    clock: Any = None
    _clock: Any = field(init=False, repr=False, default=None)

    def __post_init__(self) -> None:
        from ..events.clock import SystemClock

        self._clock = self.clock or SystemClock()

    def trigger(
        self,
        *,
        trigger_id: str,
        trigger_type: str,
        applicant: str,
        evidence_refs: list[str],
        urgency: float,
        reach_budget_ref: str | None,
        approver: str = "system:cgk-verifier",
        human_approved: bool = False,
        user_state: str = "normal",
        signal_class: str | None = None,
    ) -> ProactiveDecision:
        if trigger_type not in TRIGGER_TYPES:
            return ProactiveDecision(trigger_id, "suppressed", "T1", f"unknown_trigger_type:{trigger_type}")
        if not evidence_refs:
            return ProactiveDecision(trigger_id, "suppressed", "T1", "no_evidence_refs")
        if trigger_type == "crisis_signal" or (signal_class in CRISIS_SIGNALS) or user_state == "crisis":
            # Crisis protocol is always armed; it does not need a reach budget to apply.
            return ProactiveDecision(
                trigger_id,
                "crisis_intervention",
                "T2",
                "crisis_protocol",
                tuple(evidence_refs),
            )
        if reach_budget_ref is None:
            return ProactiveDecision(trigger_id, "suppressed", "T1", "no_reach_budget")
        # Vulnerable state: suppress ordinary outreach to avoid over-reach.
        if user_state in ("vulnerable", "fragile"):
            return ProactiveDecision(
                trigger_id, "suppressed", "T1", "vulnerable_state_suppressed", tuple(evidence_refs)
            )
        if urgency < 0.0 or urgency > 1.0:
            return ProactiveDecision(trigger_id, "suppressed", "T1", "invalid_urgency")
        now = self._clock.now_ms()
        last = self._last_outreach_ms.get(applicant)
        if self.min_interval_ms > 0 and last is not None and now - last < self.min_interval_ms:
            return ProactiveDecision(trigger_id, "suppressed", "T1", "cooldown_active", tuple(evidence_refs))
        decision = self.governance.decide(
            scope="workflow",
            applicant=applicant,
            approver=approver,
            human_approved=human_approved,
            checks_passed=True,
            user_facing=True,
            change_size=1,
        )
        if not decision["allowed"]:
            return ProactiveDecision(
                trigger_id, "suppressed", decision["tier"], decision["reason"], tuple(evidence_refs)
            )
        self._last_outreach_ms[applicant] = now
        return ProactiveDecision(trigger_id, "sent", decision["tier"], "released", tuple(evidence_refs))

    @staticmethod
    def payload(
        decision: ProactiveDecision,
        *,
        trigger_type: str,
        urgency: float,
        reach_budget_ref: str | None,
        content_hash: str,
    ) -> dict[str, Any]:
        return {
            "trigger_id": decision.trigger_id,
            "trigger_type": trigger_type,
            "evidence_refs": list(decision.evidence_refs),
            "urgency": urgency,
            "reach_budget_ref": reach_budget_ref,
            "tier": decision.tier,
            "decision": decision.decision,
            "content_hash": content_hash,
        }
