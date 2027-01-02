"""Evidence-bound optional AGH arena decision adapter.

All candidate scores and claims are supplied by the trusted, independently
evaluated host. No AGH internal API, autonomous entitlement or tool execution.
"""

from dataclasses import dataclass

from ..adapters.agh_adapter import AGHAdapter
from ..runtime.budget import _identifier, _integer
from .world import WorldLedger


@dataclass(frozen=True)
class Claim:
    slot: tuple[str, str, str]
    value: str
    support: tuple[str, ...]

    def __post_init__(self):
        if type(self.slot) is not tuple or len(self.slot) != 3:
            raise ValueError("typed slot required")
        for v in (*self.slot, self.value):
            _identifier(v)
        if type(self.support) is not tuple or not 1 <= len(self.support) <= 16:
            raise ValueError("explicit bounded support required")
        for v in self.support:
            _identifier(v)
        if len(set(self.support)) != len(self.support):
            raise ValueError("duplicate evidence id")


@dataclass(frozen=True)
class Perspective:
    name: str
    proposal: str
    claims: tuple[Claim, ...]
    score_bps: int
    evaluated: bool

    def __post_init__(self):
        _identifier(self.name)
        _identifier(self.proposal)
        _integer(self.score_bps)
        if (
            self.score_bps > 10000
            or type(self.evaluated) is not bool
            or type(self.claims) is not tuple
            or not 1 <= len(self.claims) <= 8
            or any(type(c) is not Claim for c in self.claims)
            or len({c.slot for c in self.claims}) != len(self.claims)
        ):
            raise ValueError("invalid perspective")


def decide(
    world: WorldLedger, scope, perspectives, *, effective_ms, known_ms, authorized: bool, seed=42, indexed=False
):
    """Mother-nest recommendation uses exact shared evidence, not majority vote.

    Unresolved/unsupported views stay in the receipt. A tie or AGH contested
    result is deferred; the caller may then request evidence or user review.
    Nothing here runs an action or upgrades a learning policy.
    """
    if authorized is not True:
        raise PermissionError("authorized decision request required")
    _integer(seed)
    if type(indexed) is not bool:
        raise ValueError("explicit indexed route flag required")
    rows = tuple(perspectives)
    if not 1 <= len(rows) <= 16 or any(type(r) is not Perspective for r in rows):
        raise ValueError("invalid perspectives")
    if len({r.name for r in rows}) != len(rows):
        raise ValueError("duplicate perspective")
    slots = tuple(sorted({c.slot for row in rows for c in row.claims}))
    if indexed and len(slots) > 64:
        return {
            "state": "deferred",
            "winner": None,
            "rejected": {row.name: ("evidence_slot_limit",) for row in rows},
            "ranking": (),
            "dissents": (),
            "external_action_authorized": False,
        }
    read = world.resolve_indexed_many if indexed else world.resolve_many
    snapshot = read(scope, slots, effective_ms=effective_ms, known_ms=known_ms)
    rejected = {}
    eligible = []
    for row in rows:
        errors = []
        if not row.evaluated:
            errors.append("not_independently_evaluated")
        for claim in row.claims:
            resolved = snapshot[claim.slot]
            if resolved["state"] != "resolved":
                errors.append(resolved["state"])
            elif resolved["value"] != claim.value:
                errors.append("contradicted")
            elif not set(claim.support) <= set(resolved["evidence"]):
                errors.append("stale_support")
        if errors:
            rejected[row.name] = tuple(sorted(set(errors)))
        else:
            eligible.append(row)
    if not eligible:
        return {
            "state": "deferred",
            "winner": None,
            "rejected": rejected,
            "ranking": (),
            "dissents": (),
            "external_action_authorized": False,
        }
    # AGH receives evidence identities as non-authoritative structural features.
    candidates = [
        AGHAdapter.hypothesis_candidate(
            row.name, row.proposal, sorted({v for c in row.claims for v in c.support}), row.score_bps / 10000
        )
        for row in eligible
    ]
    result = AGHAdapter.arbitrate(candidates, seed=seed, cfg=AGHAdapter.default_arena_config())
    top_score = max(row.score_bps for row in eligible)
    top_proposals = {row.proposal for row in eligible if row.score_bps == top_score}
    if result.contested or result.winner is None or len(top_proposals) > 1:
        state = "deferred"
        winner = None
    else:
        state = "recommended"
        winner = result.winner
    return {
        "state": state,
        "winner": winner,
        "rejected": rejected,
        "ranking": tuple(result.ranking),
        "dissents": tuple(result.dissents),
        "agh_version": AGHAdapter.version(),
        "external_action_authorized": False,
    }
