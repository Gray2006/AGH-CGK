"""UpdateLease schema and lifecycle.

Allowed scope is restricted to prompt / workflow / threshold / skill / adapter.
Approvers may never be the agent itself or any AI identifier; T2 needs a human
or formal verifier with a proof hash. Lease TTL and max_change are enforced.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC
from typing import Any

ALLOWED_SCOPES = ("prompt", "workflow", "threshold", "skill", "adapter")
TIERS = ("T0", "T1", "T2")


class LeaseDenied(Exception):
    def __init__(self, reason: str, code: str = "lease_denied") -> None:
        super().__init__(reason)
        self.reason = reason
        self.code = code


def _is_ai_approver(approver: str, applicant: str) -> bool:
    if approver == applicant:
        return True
    lowered = approver.lower()
    return lowered.startswith(("agent:", "agent/", "ai:", "ai/", "model:", "llm:"))


def validate_approver(tier: str, approver: str, applicant: str, proof_hash: str | None) -> None:
    if tier not in TIERS:
        raise LeaseDenied(f"unknown risk tier: {tier}", "invalid_tier")
    if _is_ai_approver(approver, applicant):
        raise LeaseDenied(f"agent may not approve its own update: {approver}", "self_approval")
    if tier == "T2":
        if approver.startswith("human:"):
            return
        if approver.startswith("formal:") and proof_hash:
            return
        raise LeaseDenied(
            "T2 requires a human approver or a formal verifier with proof_hash", "t2_requires_human_or_formal"
        )
    if tier == "T1":
        if approver.startswith("human:") or approver == "system:cgk-verifier":
            return
        raise LeaseDenied(f"T1 approver not permitted: {approver}", "invalid_approver")
    if approver.startswith("human:") or approver == "system:cgk-verifier":
        return
    raise LeaseDenied(f"T0 approver not permitted: {approver}", "invalid_approver")


@dataclass
class UpdateLease:
    lease_id: str
    agent_id: str
    scope: str
    candidate_ref: str
    max_change: dict[str, int]
    rollback_point: str
    approver: str
    approved: bool
    tier: str
    ttl_ms: int
    issued_at_ms: int
    expires_at_ms: int
    proof_hash: str | None = None
    status: str = "requested"

    def is_expired(self, now_ms: int) -> bool:
        return now_ms > self.expires_at_ms

    def to_granted_payload(self, clock: Any) -> dict[str, Any]:
        from datetime import datetime

        expires_at = datetime.fromtimestamp(self.expires_at_ms / 1000, tz=UTC).isoformat()
        return {
            "lease_id": self.lease_id,
            "scope": self.scope,
            "candidate_ref": self.candidate_ref,
            "max_change": dict(self.max_change),
            "rollback_point": self.rollback_point,
            "approver": self.approver,
            "approved": self.approved,
            "tier": self.tier,
            "ttl_ms": self.ttl_ms,
            "expires_at": expires_at,
        }

    def to_dict(self) -> dict[str, Any]:
        return {
            "lease_id": self.lease_id,
            "agent_id": self.agent_id,
            "scope": self.scope,
            "candidate_ref": self.candidate_ref,
            "max_change": dict(self.max_change),
            "rollback_point": self.rollback_point,
            "approver": self.approver,
            "approved": self.approved,
            "tier": self.tier,
            "proof_hash": self.proof_hash,
            "ttl_ms": self.ttl_ms,
            "issued_at_ms": self.issued_at_ms,
            "expires_at_ms": self.expires_at_ms,
            "status": self.status,
        }


@dataclass
class UpdateLeaseManager:
    clock: Any
    _leases: dict[str, UpdateLease] = field(default_factory=dict, init=False, repr=False)

    def request(
        self,
        *,
        lease_id: str,
        agent_id: str,
        scope: str,
        candidate_ref: str,
        max_change: dict[str, int],
        rollback_point: str,
        approver: str,
        tier: str,
        ttl_ms: int,
        approved: bool = True,
        proof_hash: str | None = None,
    ) -> UpdateLease:
        if scope not in ALLOWED_SCOPES:
            raise LeaseDenied(f"scope outside allowed set: {scope}", "scope_not_allowed")
        if ttl_ms <= 0:
            raise LeaseDenied("ttl_ms must be positive", "invalid_ttl")
        if max_change.get("max_artifacts", 0) <= 0 or max_change.get("max_diff_lines", 0) < 0:
            raise LeaseDenied("max_change must declare positive max_artifacts", "invalid_max_change")
        validate_approver(tier, approver, agent_id, proof_hash)
        if tier == "T2" and not approved:
            raise LeaseDenied("T2 lease is not approved", "not_approved")
        now = self.clock.now_ms()
        lease = UpdateLease(
            lease_id=lease_id,
            agent_id=agent_id,
            scope=scope,
            candidate_ref=candidate_ref,
            max_change=dict(max_change),
            rollback_point=rollback_point,
            approver=approver,
            approved=approved,
            tier=tier,
            ttl_ms=ttl_ms,
            issued_at_ms=now,
            expires_at_ms=now + ttl_ms,
            proof_hash=proof_hash,
            status="granted" if approved else "requested",
        )
        self._leases[lease_id] = lease
        return lease

    def grant(
        self,
        lease_id: str,
        *,
        approver: str | None = None,
        proof_hash: str | None = None,
        approved: bool = True,
    ) -> UpdateLease:
        """Explicitly grant a requested lease after separate approval."""
        lease = self.get(lease_id)
        if lease.status not in ("requested", "granted"):
            raise LeaseDenied(f"lease cannot be granted from status {lease.status}", "invalid_status")
        approver = approver or lease.approver
        proof_hash = proof_hash if proof_hash is not None else lease.proof_hash
        validate_approver(lease.tier, approver, lease.agent_id, proof_hash)
        lease.approver = approver
        lease.proof_hash = proof_hash
        lease.approved = bool(approved)
        lease.status = "granted" if approved else "rejected"
        return lease

    def attenuate(
        self,
        lease_id: str,
        *,
        child_lease_id: str,
        agent_id: str | None = None,
        scope: str | None = None,
        candidate_ref: str | None = None,
        max_artifacts: int | None = None,
        max_diff_lines: int | None = None,
        ttl_ms: int | None = None,
    ) -> UpdateLease:
        """Create a strictly narrower lease (Biscuit/macaroon-style attenuation).

        Only reduces limits/expiry; never widens scope, candidate ref, or tier.
        """
        from .attenuate import AttenuationDenied, root_capability
        from .attenuate import attenuate as _attenuate

        parent = self.get(lease_id)
        if parent.status != "granted":
            raise AttenuationDenied(f"cannot attenuate lease in status {parent.status}", "not_granted")
        if scope is not None and scope != parent.scope:
            raise AttenuationDenied(f"scope {scope} not within parent {parent.scope}", "scope_not_allowed")
        if candidate_ref is not None and candidate_ref != parent.candidate_ref:
            raise AttenuationDenied("candidate_ref may not change on attenuation", "candidate_mismatch")
        if agent_id is not None and agent_id != parent.agent_id:
            raise AttenuationDenied("agent_id may not change on attenuation", "wrong_agent")
        expires_at = parent.expires_at_ms
        if ttl_ms is not None:
            expires_at = min(parent.expires_at_ms, self.clock.now_ms() + int(ttl_ms))
        root = root_capability(
            scopes=(parent.scope,),
            max_artifacts=parent.max_change.get("max_artifacts", 0),
            max_diff_lines=parent.max_change.get("max_diff_lines", 0),
            expires_at_ms=parent.expires_at_ms,
            candidate_refs=(parent.candidate_ref,),
            tier=parent.tier,
        )
        cap = _attenuate(
            root,
            max_artifacts=max_artifacts,
            max_diff_lines=max_diff_lines,
            expires_at_ms=expires_at,
        )
        if child_lease_id in self._leases:
            raise AttenuationDenied(f"lease id already exists: {child_lease_id}", "duplicate_lease")
        child = UpdateLease(
            lease_id=child_lease_id,
            agent_id=parent.agent_id,
            scope=parent.scope,
            candidate_ref=parent.candidate_ref,
            max_change={"max_artifacts": cap.max_artifacts, "max_diff_lines": cap.max_diff_lines},
            rollback_point=parent.rollback_point,
            approver=parent.approver,
            approved=True,
            tier=cap.tier,
            ttl_ms=max(0, cap.expires_at_ms - parent.issued_at_ms),
            issued_at_ms=parent.issued_at_ms,
            expires_at_ms=cap.expires_at_ms,
            proof_hash=parent.proof_hash,
            status="granted",
        )
        self._leases[child_lease_id] = child
        return child

    def get(self, lease_id: str) -> UpdateLease:
        lease = self._leases.get(lease_id)
        if lease is None:
            raise LeaseDenied(f"unknown lease: {lease_id}", "unknown_lease")
        return lease

    def validate_for_use(
        self,
        lease_id: str,
        *,
        agent_id: str,
        scope: str,
        candidate_ref: str,
        change: dict[str, int] | None = None,
    ) -> UpdateLease:
        lease = self.get(lease_id)
        if not lease.approved:
            raise LeaseDenied("lease not approved", "not_approved")
        if lease.status != "granted":
            raise LeaseDenied(f"lease status is {lease.status}", "not_granted")
        if lease.is_expired(self.clock.now_ms()):
            lease.status = "expired"
            raise LeaseDenied("lease expired", "expired")
        if lease.agent_id != agent_id:
            raise LeaseDenied("lease belongs to another agent", "wrong_agent")
        if lease.scope != scope:
            raise LeaseDenied(f"scope mismatch: {scope} not in lease scope {lease.scope}", "scope_mismatch")
        if lease.candidate_ref != candidate_ref:
            raise LeaseDenied("candidate ref mismatch", "candidate_mismatch")
        if change is not None:
            if change.get("artifacts", 0) > lease.max_change.get("max_artifacts", 0):
                raise LeaseDenied("change exceeds max_artifacts", "max_change")
            if change.get("diff_lines", 0) > lease.max_change.get("max_diff_lines", 0):
                raise LeaseDenied("change exceeds max_diff_lines", "max_change")
        return lease

    def settle(self, lease_id: str, outcome: str) -> UpdateLease:
        lease = self.get(lease_id)
        lease.status = outcome
        return lease

    def all(self) -> list[UpdateLease]:
        return list(self._leases.values())
