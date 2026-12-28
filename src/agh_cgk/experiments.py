"""Bounded factorial designs and matched comparisons. Host owns the evaluator."""

import json
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
from itertools import product
from math import prod


@dataclass(frozen=True)
class Design:
    """Axis order is canonical. The first level of each axis is the control."""

    axes: tuple[tuple[str, tuple[int | str, ...]], ...]

    def __post_init__(self):
        if type(self.axes) is not tuple or not 1 <= len(self.axes) <= 8:
            raise ValueError("expected 1..8 axes")
        names = []
        for axis in self.axes:
            if type(axis) is not tuple or len(axis) != 2:
                raise ValueError("invalid axis")
            name, levels = axis
            if type(name) is not str or not name or name != name.strip() or len(name) > 64:
                raise ValueError("invalid axis name")
            names.append(name)
            if type(levels) is not tuple or not 2 <= len(levels) <= 32:
                raise ValueError("expected 2..32 levels")
            for level in levels:
                if type(level) is int and -(2**63) <= level < 2**63:
                    continue
                if type(level) is not str or len(level) > 256:
                    raise ValueError("invalid level")
            if len(set(levels)) != len(levels):
                raise ValueError("duplicate level")
        if len(set(names)) != len(names) or prod(len(levels) for _, levels in self.axes) > 512:
            raise ValueError("duplicate axes or more than 512 cases")
        object.__setattr__(self, "axes", tuple(sorted(self.axes)))

    def cases(self):
        """Start with the control and single changes, then add interactions."""
        names, levels = zip(*self.axes, strict=True)

        def changes(values):
            return sum(v != options[0] for v, options in zip(values, levels, strict=True))

        for values in sorted(product(*levels), key=changes):
            yield dict(zip(names, values, strict=True))

    @staticmethod
    def sample(dataset, case):
        # Deliberately independent of strategy, axis ordering and grid size.
        payload = json.dumps([dataset, case], sort_keys=True, ensure_ascii=True).encode()
        return "grid-v1:" + sha256(payload).hexdigest()


@dataclass(frozen=True)
class Contrast:
    axis: str
    control: int | str
    treatment: int | str
    gains: int
    losses: int
    ties: int
    missing: int

    @property
    def direction(self):
        if self.missing or self.gains + self.losses < 2:
            return "insufficient"
        if self.gains and self.losses:
            return "mixed"
        return "helps" if self.gains else "hurts"


def contrasts(design, dataset, outcomes):
    """Compare levels only within the same setting of every other factor."""
    result = []
    cases = list(design.cases())
    for name, levels in design.axes:
        for level in levels[1:]:
            counts = Counter()
            for case in cases:
                if case[name] != levels[0]:
                    continue
                a = outcomes.get(design.sample(dataset, case))
                b = outcomes.get(design.sample(dataset, {**case, name: level}))
                if a is None or b is None:
                    counts["missing"] += 1
                elif a == b:
                    counts["ties"] += 1
                else:
                    counts["gains" if b else "losses"] += 1
            result.append(
                Contrast(name, levels[0], level, counts["gains"], counts["losses"], counts["ties"], counts["missing"])
            )
    return tuple(result)


def shared_effects(reports):
    """Retain directions reproduced in every named dataset. No causal extrapolation."""
    if len(reports) < 2:
        return ()
    common = None
    for rows in reports.values():
        supported = {(r.axis, r.control, r.treatment, r.direction) for r in rows if r.direction in ("helps", "hurts")}
        common = supported if common is None else common & supported
    return tuple(sorted(common, key=repr))
