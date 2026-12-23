"""Single boundary to AGH public API. Nothing else imports `agh.*` outside adapters."""

from __future__ import annotations

from typing import Any

from agh import __version__ as agh_version
from agh.arena import ArbitrationResult, ArenaConfig, Calibration, CompetitiveCandidate, ScoreBreakdown, arbitrate
from agh.audit import AuditSession
from agh.contracts import (
    SCHEMA_VERSION,
    AbstractSignature,
    BudgetVector,
    CoverageClaim,
    GestaltReconstruction,
    SignedEnvelope,
    Skeleton,
    TrustLevel,
)
from agh.crypto import EnvelopeVerifier, KeyRing, ProvenanceError, ProvenanceGateway, canonical_bytes, sha256_hex
from agh.eventlog import EventLog, LogTampered
from agh.governance import GovernanceMachine, PendingApproval
from agh.ledger import BudgetExceeded, Lease, Ledger


class AGHAdapter:
    """Thin facade so CGK modules depend on one audited surface."""

    @staticmethod
    def version() -> dict[str, str]:
        return {"agh": agh_version, "schema": SCHEMA_VERSION}

    BudgetVector = BudgetVector
    SignedEnvelope = SignedEnvelope
    TrustLevel = TrustLevel
    Ledger = Ledger
    BudgetExceeded = BudgetExceeded
    Lease = Lease
    AuditSession = AuditSession
    EventLog = EventLog
    LogTampered = LogTampered
    GovernanceMachine = GovernanceMachine
    PendingApproval = PendingApproval
    ProvenanceGateway = ProvenanceGateway
    EnvelopeVerifier = EnvelopeVerifier
    KeyRing = KeyRing
    ProvenanceError = ProvenanceError
    canonical_bytes = staticmethod(canonical_bytes)
    sha256_hex = staticmethod(sha256_hex)

    @staticmethod
    def audit_session(path: str, label: str = "cgk", store_payload: bool = True) -> AuditSession:
        return AuditSession(path, label=label, store_payload=store_payload)

    @staticmethod
    def arbitrate(candidates: list[CompetitiveCandidate], *, seed: int, cfg: ArenaConfig) -> ArbitrationResult:
        return arbitrate(candidates, seed=seed, cfg=cfg)

    @staticmethod
    def default_arena_config() -> ArenaConfig:
        return ArenaConfig(
            weights={"confidence": 0.35, "structural": 0.15, "update": 0.10, "vertical": 0.15, "coverage": 0.25},
            dissent_tau=0.05,
            dissent_score_floor=0.0,
            top_k=1,
            diversity_min_pairwise=0.2,
            diversity_min_clusters=2,
            oversample_factor=2,
            min_vertical_moves=0,
            calibration=Calibration(bins=((0.0, 1.0, 0.5),), verifier_weight=0.7, self_report_weight=0.3),
        )

    @staticmethod
    def hypothesis_candidate(
        hypothesis_id: str, statement: str, features: list[str], score: float, trust: int = 1
    ) -> CompetitiveCandidate:
        skeleton = Skeleton(
            skeleton_id=f"sk-{hypothesis_id}",
            nodes=list(features) or ["root"],
            required_items=list(features) or ["root"],
        )
        reconstruction = GestaltReconstruction(
            child_id=hypothesis_id,
            contract_id=f"contract-{hypothesis_id}",
            skeleton_id=skeleton.skeleton_id,
            parts=list(skeleton.nodes),
            coverage=CoverageClaim(covered=list(skeleton.nodes)),
            signature=AbstractSignature(signature_id=f"sig-{hypothesis_id}", features=list(features) or ["root"]),
            self_confidence=max(0.0, min(1.0, float(score))),
            content={"edges": []},
            summary=statement,
        )
        breakdown = ScoreBreakdown(
            candidate_id=hypothesis_id,
            confidence=float(score),
            structural=0.0,
            update=0.0,
            vertical_consistency=0.0,
            coverage=1.0,
            score=float(score),
            n_vertical=0,
        )
        return CompetitiveCandidate(reconstruction=reconstruction, breakdown=breakdown, trust=trust)

    @staticmethod
    def smoke() -> dict[str, Any]:
        ledger = Ledger(BudgetVector(compute_units=10, wall_ms=1000, usd=1.0))
        lease = ledger.reserve(
            owner="purpose:execution:test:smoke",
            reserved=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
            max_tokens=10,
            key="smoke",
        )
        ledger.settle(lease.lease_id, BudgetVector(compute_units=1, wall_ms=10, usd=0.01))
        machine = GovernanceMachine(frozen=None)
        return {"agh": agh_version, "schema": SCHEMA_VERSION, "state": machine.state}
