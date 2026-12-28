"""Bounded synthesis over host-approved operations and opaque sample IDs."""

import json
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


def search(operations, outcomes, evaluate, excluded, budget):
    """Evaluate failures first, then seek regressions on previously passing inputs."""
    ordered = sorted(outcomes, key=outcomes.get)
    witnesses = {}
    tested = 0
    for depth in range(1, min(3, len(operations)) + 1):
        for steps in permutations(operations, depth):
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
