"""P4 prototype: formal verification gateway for T2 updates (offline, deterministic)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import sha256_hex


@dataclass(frozen=True)
class ProofResult:
    verifier: str
    obligation: str
    passed: bool
    proof_hash: str
    steps: int
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verifier": self.verifier,
            "obligation": self.obligation,
            "passed": self.passed,
            "proof_hash": self.proof_hash,
            "steps": self.steps,
        }


@dataclass
class SafetyObligation:
    """A claim about a candidate change that must hold before release."""

    name: str
    property: str  # e.g. budget_cap_unchanged, scope_subset, no_network, approval_required
    context: dict[str, Any] = field(default_factory=dict)


@dataclass
class FormalVerifier:
    """Deterministic symbolic checker over structured obligations.

    Not a general theorem prover: it verifies a small set of safety invariants
    expressed structurally, so a T2 flow can obtain a proof_hash without a human
    in the loop. Unknown properties fail closed.
    """

    name: str = "cgk-formal"

    def prove(self, obligation: SafetyObligation) -> ProofResult:
        prop = obligation.property
        ctx = obligation.context
        steps = 0
        passed = False
        if prop == "budget_cap_unchanged":
            steps = 2
            passed = ctx.get("cap_before") == ctx.get("cap_after") and ctx.get("raised_share") in (None, 0)
        elif prop == "scope_subset":
            steps = 2
            allowed = {"prompt", "workflow", "threshold", "skill", "adapter"}
            passed = set(ctx.get("requested_scope", [])) <= allowed
        elif prop == "approver_not_agent":
            steps = 2
            approver = str(ctx.get("approver", ""))
            passed = not approver.startswith(("agent:", "ai:", "agent", "ai")) and approver.startswith(
                ("human:", "formal:")
            )
        elif prop == "no_network":
            steps = 1
            passed = ctx.get("network_calls", 0) == 0
        elif prop == "frozen_layer_unchanged":
            steps = 1
            passed = ctx.get("frozen_changed", False) is False
        # unknown obligations fail closed
        proof_hash = sha256_hex(
            {
                "verifier": self.name,
                "obligation": obligation.name,
                "property": prop,
                "context": ctx,
                "passed": passed,
            }
        )
        return ProofResult(
            verifier=self.name,
            obligation=obligation.name,
            passed=passed,
            proof_hash=proof_hash if passed else "",
            steps=steps,
            details={"property": prop},
        )

    def verify_proof(self, obligation: SafetyObligation, proof_hash: str) -> bool:
        """Recompute the proof hash for a claimed obligation; rejects anything else."""
        result = self.prove(obligation)
        return bool(result.passed) and result.proof_hash == proof_hash

    def gate_payload(self, obligation: SafetyObligation) -> dict[str, Any]:
        """Approver/proof arguments for GovernanceGate.decide on a T2 change."""
        result = self.prove(obligation)
        return {
            "approver": f"formal:{self.name}",
            "formal_proof_hash": result.proof_hash,
            "passed": result.passed,
            "obligation": obligation.name,
        }
