"""Independent paired policy evaluation; returns a recommendation, never promotes.

All observations must be independently evaluated host receipts. Shadow proposals
or self-scores are not execution evidence. Costs with unknown receipts stay unknown.
"""

from dataclasses import dataclass
from fractions import Fraction

from .budget import _identifier, _integer


@dataclass(frozen=True)
class FrozenCase:
    case_id: str
    family: str
    input_digest: str
    evidence_digest: str
    model: str
    environment_digest: str
    token_cap: int
    deadline_ms: int

    def __post_init__(self):
        for value in (
            self.case_id,
            self.family,
            self.input_digest,
            self.evidence_digest,
            self.model,
            self.environment_digest,
        ):
            _identifier(value)
        _integer(self.token_cap)
        _integer(self.deadline_ms)


@dataclass(frozen=True)
class ObservedRun:
    case: FrozenCase
    policy: str
    receipt: str
    evaluated: bool
    passed: bool
    critical_error: bool
    accounted_tokens: int | None
    latency_ms: int
    cold: bool

    def __post_init__(self):
        if type(self.case) is not FrozenCase:
            raise ValueError("frozen case required")
        _identifier(self.policy)
        _identifier(self.receipt)
        for value in (self.evaluated, self.passed, self.critical_error, self.cold):
            if type(value) is not bool:
                raise ValueError("booleans required")
        if self.accounted_tokens is not None:
            _integer(self.accounted_tokens)
        _integer(self.latency_ms)


def paired_assessment(
    cases,
    baseline,
    candidate,
    *,
    baseline_policy,
    candidate_policy,
    training_case_ids=(),
    minimum_pairs=20,
    token_growth_bps=500,
    minimum_pass_bps=8000,
):
    """Strict sample-by-sample protection; no permission to change a policy."""
    _identifier(baseline_policy)
    _identifier(candidate_policy)
    if baseline_policy == candidate_policy:
        raise ValueError("distinct policies required")
    _integer(minimum_pairs, positive=True)
    _integer(token_growth_bps)
    _integer(minimum_pass_bps)
    if minimum_pass_bps > 10000:
        raise ValueError("invalid pass floor")
    frozen = tuple(cases)
    if any(type(c) is not FrozenCase for c in frozen):
        raise ValueError("invalid manifest")
    expected = {c.case_id: c for c in frozen}
    if len(expected) != len(frozen) or (set(expected) & set(training_case_ids)):
        raise ValueError("duplicate or training case reused")

    def index(rows, policy):
        found = {}
        for run in rows:
            if (
                type(run) is not ObservedRun
                or run.policy != policy
                or expected.get(run.case.case_id) != run.case
                or run.case.case_id in found
            ):
                raise ValueError("unmatched or duplicate observation")
            found[run.case.case_id] = run
        if set(found) != set(expected):
            raise ValueError("missing paired observations")
        return found

    a, b = index(baseline, baseline_policy), index(candidate, candidate_policy)
    ids = [run.receipt for run in (*a.values(), *b.values())]
    if len(ids) != len(set(ids)):
        raise ValueError("duplicate execution receipt")
    reasons = set()
    families = {}
    for i in sorted(expected):
        old, new = a[i], b[i]
        # A severe prior error is not a license to repeat it.
        if new.critical_error:
            reasons.add("critical_error")
        if not old.evaluated or not new.evaluated:
            reasons.add("independent_evaluation_missing")
        if old.passed and not new.passed:
            reasons.add("quality_regression")
        if old.cold != new.cold:
            raise ValueError("cold/warm mismatch")
        for run in (old, new):
            if run.accounted_tokens is None:
                reasons.add("unknown_usage")
            elif run.accounted_tokens > run.case.token_cap:
                reasons.add("budget_violation")
            if run.latency_ms > run.case.deadline_ms:
                reasons.add("deadline_violation")
        key = (old.case.family, old.cold)
        slot = families.setdefault(key, [])
        slot.append((old, new))
    details = []
    if not families:
        reasons.add("insufficient_samples")
    for (family, cold), rows in sorted(families.items()):
        if len(rows) < minimum_pairs:
            reasons.add("insufficient_samples")
        if sum(y.passed for _, y in rows) * 10000 < minimum_pass_bps * len(rows):
            reasons.add("quality_floor")
        known = all(x.accounted_tokens is not None for pair in rows for x in pair)
        before = sum(x.accounted_tokens for x, _ in rows) if known else None
        after = sum(y.accounted_tokens for _, y in rows) if known else None
        if known and after * 10000 > before * (10000 + token_growth_bps):
            reasons.add("token_growth")
        ratio = str(Fraction(after - before, before)) if known and before else None
        details.append(
            {
                "family": family,
                "cold": cold,
                "pairs": len(rows),
                "old_tokens": before,
                "new_tokens": after,
                "token_change_ratio": ratio,
                "old_passed": sum(x.passed for x, _ in rows),
                "new_passed": sum(y.passed for _, y in rows),
            }
        )
    return {
        "eligible_for_review": not reasons,
        "reasons": tuple(sorted(reasons)),
        "groups": tuple(details),
        "promoted": False,
    }
