"""Deterministic route selection over host-verified candidate qualities.

Quality is expressed in integer basis points from independent evaluation,
not a model's confidence. No candidate may relax authorization or evidence.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Route:
    name: str
    tier: int
    tokens: int
    latency_ms: int
    quality: int
    evidence_ok: bool
    authorized: bool

    def __post_init__(self):
        if type(self.name) is not str or not self.name or len(self.name) > 256:
            raise ValueError("invalid name")
        for value, upper in (
            (self.tier, 3),
            (self.tokens, 2**62 - 1),
            (self.latency_ms, 2**62 - 1),
            (self.quality, 10000),
        ):
            if type(value) is not int or not 0 <= value <= upper:
                raise ValueError("invalid route quantity")
        if type(self.evidence_ok) is not bool or type(self.authorized) is not bool:
            raise ValueError("invalid route eligibility")
        if self.tier == 0 and self.tokens:
            raise ValueError("local route cannot consume model tokens")


def validate_routes(routes, minimum_quality, budget, deadline_ms):
    for value, upper in ((minimum_quality, 10000), (budget, 2**62 - 1), (deadline_ms, 2**62 - 1)):
        if type(value) is not int or not 0 <= value <= upper:
            raise ValueError("invalid routing constraint")
    rows = tuple(routes)
    if any(type(r) is not Route for r in rows) or len({r.name for r in rows}) != len(rows):
        raise ValueError("invalid or duplicate routes")
    return rows


def choose_route(routes, *, minimum_quality: int, budget: int, deadline_ms: int) -> Route | None:
    """Cheapest feasible route; no feasible route yields a pause, never fabricated success."""
    rows = validate_routes(routes, minimum_quality, budget, deadline_ms)
    return min(
        (
            r
            for r in rows
            if r.authorized
            and r.evidence_ok
            and r.quality >= minimum_quality
            and r.tokens <= budget
            and r.latency_ms <= deadline_ms
        ),
        key=lambda r: (r.tokens, r.latency_ms, r.tier, -r.quality, r.name),
        default=None,
    )
