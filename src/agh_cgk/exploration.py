"""Local experimental design over host-approved integer ranges."""

from dataclasses import dataclass
from itertools import pairwise


@dataclass(frozen=True)
class Experiment:
    goal: str
    value: int
    reason: str
    sample: str
    source: str | None = None


def transitions(points):
    """Only adjacent measured outcomes establish a local change."""
    return sorted(x for x in points if x + 1 in points and points[x] != points[x + 1])


def next_point(points, low, high, sources):
    for value in (low, high):
        if value not in points:
            return value, "endpoint", None
    # An observed local change always takes precedence over a foreign hint
    # once either of its neighbours contradicts that hint.
    for source, history in sources:
        for edge in transitions(history):
            if not low <= edge < high:
                continue
            if any(x in points and points[x] != history[x] for x in (edge, edge + 1)):
                continue
            for x in (edge, edge + 1):
                if x not in points:
                    return x, "transfer", source
    ordered = sorted(points)
    gaps = [(points[a] != points[b], b - a, -a) for a, b in pairwise(ordered) if b - a > 1]
    if gaps:
        changed, width, negative_start = max(gaps)
        return -negative_start + width // 2, "boundary" if changed else "coverage", None
    return None
