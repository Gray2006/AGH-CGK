"""Bounded synthesis over host-approved operations and opaque sample IDs."""

import json
from collections import deque
from dataclasses import dataclass
from hashlib import sha256
from itertools import permutations


@dataclass(frozen=True)
class Pipeline:
    steps: tuple[str, ...]

    @property
    def strategy(self):
        payload = json.dumps(self.steps, separators=(",", ":")).encode()
        return "pipeline-v1:" + sha256(payload).hexdigest()


@dataclass(frozen=True)
class SearchResult:
    candidate: Pipeline | None
    tested: int
    counterexamples: tuple[str, ...]
    exhausted: bool


def _permutations(operations):
    for depth in range(1, min(3, len(operations)) + 1):
        yield from permutations(operations, depth)


def transfer_plans(operations, seed):
    """Prioritize a validated source and single-step extensions, then resume normal discovery."""
    tried = {seed}
    yield seed
    if len(seed) < 3:
        for step in operations:
            if step not in seed:
                for plan in ((step, *seed), (*seed, step)):
                    tried.add(plan)
                    yield plan
    for plan in _permutations(operations):
        if plan not in tried:
            yield plan


def search(operations, outcomes, evaluate, excluded, budget, *, candidates=None):
    """Evaluate failures first, then seek regressions on previously passing inputs."""
    ordered = sorted(outcomes, key=outcomes.get)
    witnesses = {}
    tested = 0
    if candidates is None:
        candidates = _permutations(operations)
    for steps in candidates:
        plan = Pipeline(steps)
        if plan.strategy in excluded:
            continue
        if tested == budget:
            return SearchResult(None, tested, tuple(witnesses), True)
        tested += 1
        for sample in ordered:
            passed = evaluate(sample, steps)
            if type(passed) is not bool:
                raise ValueError("expected a boolean result from the evaluator")
            if not passed:
                witnesses[sample] = None
                # Test a known counterexample first on the next candidate.
                ordered = [sample] + [other for other in ordered if other != sample]
                break
        else:
            return SearchResult(plan, tested, tuple(witnesses), False)
    return SearchResult(None, tested, tuple(witnesses), False)


@dataclass(frozen=True)
class Contract:
    """Capabilities are additive. Operations must preserve existing capabilities."""

    requires: frozenset[str]
    provides: frozenset[str]

    def __post_init__(self):
        for values in (self.requires, self.provides):
            if not isinstance(values, frozenset) or any(
                type(v) is not str or not v.strip() or v != v.strip() for v in values
            ):
                raise ValueError("expected a frozenset of capability names")
        if not self.provides:
            raise ValueError("missing operation output")


def plans(contracts, available, required):
    """Enumerate shortest feasible plans first. Repeated capabilities don't unlock new tasks."""

    Contract(available, required)
    if required <= available:
        raise ValueError("goal already satisfied")
    needed = set(required)
    for _ in contracts:
        for rule in contracts.values():
            if rule.provides & needed:
                needed.update(rule.requires)
    queue = deque([((), available)])
    expanded = 0
    while queue:
        steps, known = queue.popleft()
        if required <= known:
            yield steps
            continue
        expanded += 1
        if expanded > 1024:
            raise RuntimeError("planning expansion limit reached")
        for name, rule in sorted(contracts.items()):
            if rule.requires <= known and (rule.provides - known) & needed:
                queue.append(((*steps, name), known | rule.provides))


def ablate(plan, samples, evaluate):
    """Find a discovery witness for each removed step. Never access review samples."""
    if not isinstance(plan, Pipeline) or not 1 <= len(plan.steps) <= 16 or len(set(plan.steps)) != len(plan.steps):
        raise ValueError("expected a nonempty pipeline with distinct operations")
    for sample in samples:
        if evaluate(sample, plan.steps) is not True:
            raise ValueError("full pipeline must pass before ablation")
    results = {}
    for index, step in enumerate(plan.steps):
        reduced = plan.steps[:index] + plan.steps[index + 1 :]
        results[step] = None
        for sample in samples:
            passed = evaluate(sample, reduced)
            if type(passed) is not bool:
                raise ValueError("expected boolean ablation result")
            if not passed:
                results[step] = sample
                break
    return results


def subgoals(targets, groups, available):
    """Resolve nested all-of goals to distinct leaf requirements for compose."""
    Contract(available, targets)
    if len(groups) > 64:
        raise ValueError("too many subgoal groups")
    resolved = {}
    visiting = set()

    def expand(name):
        if name in available:
            return frozenset()
        if name not in groups:
            return frozenset([name])
        if name in visiting:
            raise ValueError("cyclic subgoal")
        if name not in resolved:
            children = groups[name]
            Contract(frozenset(), children)
            visiting.add(name)
            resolved[name] = frozenset().union(*(expand(c) for c in sorted(children)))
            visiting.remove(name)
        return resolved[name]

    return frozenset().union(*(expand(t) for t in sorted(targets)))
