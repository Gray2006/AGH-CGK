"""T0/T1/T2 risk routing and the AGH GovernanceMachine-backed gate."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import GovernanceMachine, PendingApproval


@dataclass(frozen=True)
class RiskAssessment:
    tier: str
    reasons: tuple[str, ...] = ()


@dataclass
class RiskRouter:
    """Map a proposed change to T0/T1/T2. AI self-approval is never a valid input."""

    low_risk_scopes: tuple[str, ...] = ("prompt", "workflow", "threshold")
    medium_risk_scopes: tuple[str, ...] = ("skill", "adapter")

    def assess(
        self,
        *,
        scope: str,
        affects_safety_boundary: bool = False,
        affects_frozen_layer: bool = False,
        user_facing: bool = False,
        formal_required: bool = False,
        change_size: int = 0,
    ) -> RiskAssessment:
        reasons: list[str] = []
        if affects_frozen_layer:
            return RiskAssessment("T2", ("frozen_layer",))
        if affects_safety_boundary:
            return RiskAssessment("T2", ("safety_boundary",))
        if scope not in self.low_risk_scopes and scope not in self.medium_risk_scopes:
            return RiskAssessment("T2", ("outside_allowed_scope",))
        tier = "T0"
        if scope in self.low_risk_scopes:
            tier = "T0"
            reasons.append(f"low_risk_scope:{scope}")
        else:
            tier = "T1"
            reasons.append(f"medium_risk_scope:{scope}")
        if user_facing:
            tier = "T1"
            reasons.append("user_facing")
        if formal_required:
            tier = "T2"
            reasons.append("formal_required")
        if change_size > 50:
            tier = "T1"
            reasons.append(f"large_change:{change_size}")
        return RiskAssessment(tier, tuple(reasons))


def _is_ai_approver(approver: str, applicant: str) -> bool:
    if approver == applicant:
        return True
    lowered = approver.lower()
    return lowered.startswith(("agent:", "agent/", "ai:", "ai/", "model:", "llm:"))


@dataclass
class GovernanceGate:
    """Drives an AGH GovernanceMachine; enforces human/formal approval for T2."""

    machine: GovernanceMachine = field(default_factory=lambda: GovernanceMachine(frozen=None))
    router: RiskRouter = field(default_factory=RiskRouter)
    _history: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False)

    def decide(
        self,
        *,
        scope: str,
        applicant: str,
        approver: str,
        human_approved: bool = False,
        formal_proof_hash: str | None = None,
        checks_passed: bool = False,
        affects_safety_boundary: bool = False,
        affects_frozen_layer: bool = False,
        user_facing: bool = False,
        formal_required: bool = False,
        change_paths: Iterable[str] = (),
        change_size: int = 0,
        approved_override: bool | None = None,
    ) -> dict[str, Any]:
        assessment = self.router.assess(
            scope=scope,
            affects_safety_boundary=affects_safety_boundary,
            affects_frozen_layer=affects_frozen_layer,
            user_facing=user_facing,
            formal_required=formal_required,
            change_size=change_size,
        )
        tier = assessment.tier
        ai_attempt = _is_ai_approver(approver, applicant)
        if ai_attempt:
            self._history.append(
                {"tier": tier, "decision": "rejected", "reason": "agent_cannot_self_approve", "applicant": applicant}
            )
            return {
                "allowed": False,
                "tier": tier,
                "reason": "agent_cannot_self_approve",
                "reasons": list(assessment.reasons),
            }
        if tier == "T2":
            formal_ok = bool(approver.startswith("formal:") and formal_proof_hash)
            human_ok = bool(human_approved and approver.startswith("human:"))
            if not (formal_ok or human_ok):
                self._history.append(
                    {
                        "tier": tier,
                        "decision": "rejected",
                        "reason": "t2_requires_human_or_formal",
                        "applicant": applicant,
                    }
                )
                return {
                    "allowed": False,
                    "tier": tier,
                    "reason": "t2_requires_human_or_formal",
                    "reasons": list(assessment.reasons),
                }
        if tier == "T1" and not checks_passed and not human_approved:
            self._history.append(
                {
                    "tier": tier,
                    "decision": "rejected",
                    "reason": "t1_requires_verification_or_human",
                    "applicant": applicant,
                }
            )
            return {
                "allowed": False,
                "tier": tier,
                "reason": "t1_requires_verification_or_human",
                "reasons": list(assessment.reasons),
            }
        # Each proposed change has its own AGH governance lifecycle, but must
        # inherit any frozen layer guard the caller configured.
        frozen_layer = getattr(self.machine, "frozen", None)
        self.machine = GovernanceMachine(frozen=frozen_layer)
        # AGH's transition() models T2 approval via `human_approved`; a valid
        # formal proof is treated as that approval signal here.
        approved_signal = bool(
            human_approved or (tier == "T2" and approver.startswith("formal:") and formal_proof_hash)
        )
        # Drive the AGH state machine for the allowed path.
        try:
            self.machine.transition(
                "VALIDATING",
                tier=tier,
                human_approved=approved_signal,
                change_paths=change_paths,
                reason="cgk.validate",
            )
            if tier == "T0":
                self.machine.bump_recheck()
            self.machine.transition(
                "VERIFIED", tier=tier, human_approved=approved_signal, change_paths=change_paths, reason="cgk.verify"
            )
            self.machine.transition(
                "RELEASED", tier=tier, human_approved=approved_signal, change_paths=change_paths, reason="cgk.release"
            )
        except PendingApproval as exc:
            self._history.append(
                {"tier": tier, "decision": "rejected", "reason": "pending_approval", "applicant": applicant}
            )
            return {"allowed": False, "tier": tier, "reason": "pending_approval", "reasons": [str(exc)]}
        except Exception as exc:  # frozen guard / invalid transition -> conservative deny
            self._history.append({"tier": tier, "decision": "rejected", "reason": str(exc), "applicant": applicant})
            return {
                "allowed": False,
                "tier": tier,
                "reason": f"governance_error:{exc}",
                "reasons": list(assessment.reasons),
            }
        self._history.append(
            {"tier": tier, "decision": "allowed", "reason": "released", "applicant": applicant, "approver": approver}
        )
        return {
            "allowed": True,
            "tier": tier,
            "reason": "released",
            "reasons": list(assessment.reasons),
            "state": self.machine.state,
            "approver": approver,
        }

    def history(self) -> list[dict[str, Any]]:
        return list(self._history)
