"""Adapter for AGH arena arbitration (uses only public arena modules)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import (
    AbstractSignature,
    ArbitrationResult,
    ArenaConfig,
    Calibration,
    CompetitiveCandidate,
    CoverageClaim,
    GestaltReconstruction,
    ScoreBreakdown,
    Skeleton,
    arbitrate,
)

DEFAULT_CONFIG = ArenaConfig(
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


@dataclass
class HypothesisCandidate:
    hypothesis_id: str
    statement: str
    features: list[str]
    score: float
    trust: int = 1
    verifier_score: float | None = None


def candidate_from_hypothesis(
    hypothesis_id: str,
    statement: str,
    features: list[str],
    score: float,
    *,
    trust: int = 1,
) -> CompetitiveCandidate:
    """Wrap a hypothesis in the AGH arena tuple for arbitration."""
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


@dataclass
class ArenaArbiter:
    cfg: ArenaConfig = field(default_factory=lambda: DEFAULT_CONFIG)
    seed: int = 0

    def arbitrate_hypotheses(self, candidates: list[CompetitiveCandidate]) -> ArbitrationResult:
        return arbitrate(candidates, seed=self.seed, cfg=self.cfg)

    def arbitrate_scored(self, hypotheses: list[dict[str, Any]]) -> dict[str, Any]:
        candidates = [
            candidate_from_hypothesis(
                h["hypothesis_id"],
                h.get("statement", ""),
                list(h.get("features", [])),
                float(h["score"]),
                trust=int(h.get("trust", 1)),
            )
            for h in hypotheses
        ]
        result = self.arbitrate_hypotheses(candidates)
        return {
            "winner": result.winner,
            "ranking": list(result.ranking),
            "contested": result.contested,
            "dissents": list(result.dissents),
            "seed": result.seed,
        }
