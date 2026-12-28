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


def adaptive_point(points, low, high, sources):
    """Rank measured thresholds, bounding the remaining binary-search depth."""
    fallback = next_point(points, low, high, ())
    if not fallback or fallback[1] != "boundary":
        return fallback

    def bracket(history):
        ordered = sorted(history)
        changes = [(a, b) for a, b in pairwise(ordered) if history[a] != history[b]]
        return changes[0] if len(changes) == 1 else None

    interval = bracket(points)
    if interval is None:
        return fallback
    left, right = interval
    votes = {}
    edges = []
    for name, history in sources:
        pair = bracket(history)
        if pair is None:
            continue
        x, y = pair
        if y == x + 1 and history[x] == points[left]:
            edges.append(x)
            if left <= x < right:
                votes.setdefault(x, []).append(name)
    # Repeated thresholds in the completed goals justify spending probes
    # on a minority threshold as well. Count each completed goal only once.
    shared = len(edges) - len(set(edges))
    reuse = shared > 0 and 3 * shared >= len(edges)
    # ceil(log2(width)) midpoint probes suffice for a bracket of this width.
    # Charge every prior interior observation, including unsuccessful hints.
    remaining = (high - low - 1).bit_length() - (len(points) - 2)
    for edge, names in sorted(votes.items(), key=lambda item: (-len(item[1]), abs(item[0] - fallback[0]), item[0])):
        if len(names) == 1 and len(sources) > 1 and not reuse:
            continue
        for value in sorted((edge, edge + 1), key=lambda x: abs(x - fallback[0])):
            if value in points:
                continue
            width = max(value - left, right - value)
            if 1 + (width - 1).bit_length() <= remaining + (2 if reuse else int(len(names) >= 2)):
                return value, "transfer", names[0]
    return fallback
