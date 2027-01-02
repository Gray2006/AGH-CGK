"""Bounded, auditable induction for host-verified strategy experiments.

This proposes conditional strategy rules, not new authority or executable
code. Learner uses only training receipts; predictions are frozen before
held-out outcomes. Existing SkillGraph remains the only promotion boundary.
"""

import hashlib
import json
from dataclasses import asdict, dataclass
from itertools import combinations
from statistics import median

from ..runtime.budget import _identifier, _integer
from ..skills.graph import SkillGraph


def _digest(obj):
    return hashlib.sha256(
        json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass(frozen=True)
class Case:
    case_id: str
    domain: str
    attributes: tuple[tuple[str, str], ...]
    input_digest: str

    def __post_init__(self):
        for value in (self.case_id, self.domain, self.input_digest):
            _identifier(value)
        if type(self.attributes) is not tuple or not 1 <= len(self.attributes) <= 16:
            raise ValueError("bounded typed attributes")
        fields = []
        for item in self.attributes:
            if type(item) is not tuple or len(item) != 2:
                raise ValueError("attribute pair required")
            key, value = item
            _identifier(key)
            _identifier(value)
            fields.append(key)
        if len(fields) != len(set(fields)):
            raise ValueError("duplicate attribute")
        object.__setattr__(self, "attributes", tuple(sorted(self.attributes)))


@dataclass(frozen=True)
class MethodOutcome:
    method: str
    passed: bool | None
    elapsed_us: int | None

    def __post_init__(self):
        _identifier(self.method)
        if self.passed is not None and type(self.passed) is not bool:
            raise ValueError("outcome must be boolean or unknown")
        if self.elapsed_us is not None:
            _integer(self.elapsed_us)


@dataclass(frozen=True)
class CheckedCase:
    case: Case
    receipt: str
    split: str
    outcomes: tuple[MethodOutcome, ...]

    def __post_init__(self):
        if type(self.case) is not Case or self.split not in ("train", "holdout"):
            raise ValueError("invalid evaluation case")
        _identifier(self.receipt)
        if (
            type(self.outcomes) is not tuple
            or not 1 <= len(self.outcomes) <= 32
            or any(type(x) is not MethodOutcome for x in self.outcomes)
            or len({x.method for x in self.outcomes}) != len(self.outcomes)
        ):
            raise ValueError("unique measured methods required")


@dataclass(frozen=True)
class Rule:
    condition: tuple[tuple[str, str], ...]
    method: str
    support: tuple[str, ...]
    domains: tuple[str, ...]


@dataclass(frozen=True)
class RuleBook:
    rules: tuple[Rule, ...]
    training_ids: tuple[str, ...]
    training_domains: tuple[str, ...]
    training_receipts: tuple[str, ...]
    training_input_digests: tuple[str, ...]
    training_digest: str
    context_guard: tuple[tuple[str, tuple[str, ...]], ...]

    def predict(self, case: Case):
        if type(case) is not Case:
            raise ValueError("typed case required")
        mapping = dict(case.attributes)
        if any(mapping.get(key) not in values for key, values in self.context_guard):
            return None
        matching = tuple(r for r in self.rules if set(r.condition) <= set(case.attributes))
        specificity = max((len(r.condition) for r in matching), default=0)
        methods = {r.method for r in matching if len(r.condition) == specificity}
        if len(methods) != 1:
            return None
        return next(iter(methods))


def induce(
    checked,
    *,
    allowed_attributes,
    minimum_support=4,
    minimum_domains=2,
    independently_verified: bool,
    authorized: bool,
    guard_attributes=(),
    max_conditions=1,
):
    """Induce bounded one/two-condition patterns with no known counterexamples.

    Costs are observed samples, not general latency guarantees. Missing or
    unknown executions are not evidence for a successful strategy.
    """
    if independently_verified is not True or authorized is not True:
        raise PermissionError("host-independent training approval required")
    _integer(minimum_support, positive=True)
    _integer(minimum_domains, positive=True)
    if type(max_conditions) is not int or not 1 <= max_conditions <= 2:
        raise ValueError("bounded rule conditions")
    rows = tuple(checked)
    if not 1 <= len(rows) <= 4096 or any(type(r) is not CheckedCase or r.split != "train" for r in rows):
        raise ValueError("only bounded training receipts")
    if (
        len({r.case.case_id for r in rows}) != len(rows)
        or len({r.receipt for r in rows}) != len(rows)
        or len({r.case.input_digest for r in rows}) != len(rows)
    ):
        raise ValueError("duplicate training case/input/receipt")
    attrs = tuple(allowed_attributes)
    if not attrs or len(attrs) > 16:
        raise ValueError("explicit candidate attributes required")
    for attr in attrs:
        _identifier(attr)
    guard = tuple(guard_attributes)
    if len(set(guard)) != len(guard) or len(guard) > 16:
        raise ValueError("invalid guarded attributes")
    for key in guard:
        _identifier(key)
        if any(key not in dict(r.case.attributes) for r in rows):
            raise ValueError("guard attribute missing in training")
    context_guard = tuple((k, tuple(sorted({dict(r.case.attributes)[k] for r in rows}))) for k in sorted(guard))
    group = {}
    for row in rows:
        features = [cond for cond in row.case.attributes if cond[0] in attrs]
        for n in range(1, max_conditions + 1):
            for cond in combinations(features, n):
                group.setdefault(cond, []).append(row)
    rules = []
    for cond, members in sorted(group.items()):
        domains = tuple(sorted({r.case.domain for r in members}))
        if len(members) < minimum_support or len(domains) < minimum_domains:
            continue
        methods = sorted({o.method for r in members for o in r.outcomes})
        eligible = []
        for method in methods:
            observed = [next((o for o in r.outcomes if o.method == method), None) for r in members]
            if any(o is None or o.passed is not True or o.elapsed_us is None for o in observed):
                continue
            eligible.append((median(o.elapsed_us for o in observed), method))
        if eligible:
            _, method = min(eligible)
            rules.append(Rule(cond, method, tuple(sorted(r.case.case_id for r in members)), domains))
    return RuleBook(
        tuple(rules),
        tuple(sorted(r.case.case_id for r in rows)),
        tuple(sorted({r.case.domain for r in rows})),
        tuple(sorted(r.receipt for r in rows)),
        tuple(sorted(r.case.input_digest for r in rows)),
        _digest([asdict(r) for r in sorted(rows, key=lambda r: r.case.case_id)]),
        context_guard,
    )


@dataclass(frozen=True)
class FrozenPredictions:
    training_digest: str
    manifest_digest: str
    cases: tuple[Case, ...]
    predicted_methods: tuple[str | None, ...]
    training_ids: tuple[str, ...]
    training_receipts: tuple[str, ...]
    training_input_digests: tuple[str, ...]


def freeze_predictions(book: RuleBook, cases, *, require_new_domain=True):
    rows = tuple(cases)
    if (
        type(book) is not RuleBook
        or type(require_new_domain) is not bool
        or not rows
        or any(type(c) is not Case for c in rows)
        or len({r.case_id for r in rows}) != len(rows)
        or len({r.input_digest for r in rows}) != len(rows)
    ):
        raise ValueError("independent manifest required")
    if set(book.training_input_digests) & {r.input_digest for r in rows}:
        raise ValueError("training input leaked into holdout")
    if set(book.training_ids) & {r.case_id for r in rows}:
        raise ValueError("training case leaked into holdout")
    if require_new_domain and set(book.training_domains) & {r.domain for r in rows}:
        raise ValueError("training domain reused")
    return FrozenPredictions(
        book.training_digest,
        _digest([asdict(r) for r in rows]),
        rows,
        tuple(book.predict(r) for r in rows),
        book.training_ids,
        book.training_receipts,
        book.training_input_digests,
    )


def assess_predictions(frozen: FrozenPredictions, observations, *, independently_verified: bool):
    if independently_verified is not True:
        raise PermissionError("independent outcome receipts required")
    if (
        type(frozen) is not FrozenPredictions
        or frozen.manifest_digest != _digest([asdict(c) for c in frozen.cases])
        or len(frozen.cases) != len(frozen.predicted_methods)
        or set(frozen.training_ids) & {c.case_id for c in frozen.cases}
        or set(frozen.training_input_digests) & {c.input_digest for c in frozen.cases}
    ):
        raise ValueError("corrupted or overlapping frozen manifest")
    rows = tuple(observations)
    if any(type(r) is not CheckedCase or r.split != "holdout" for r in rows):
        raise ValueError("heldout receipts required")
    index = {r.case.case_id: r for r in rows}
    ids = {r.receipt for r in rows}
    if (
        len(index) != len(rows)
        or len(ids) != len(rows)
        or ids & set(frozen.training_receipts)
        or set(index) != {c.case_id for c in frozen.cases}
    ):
        raise ValueError("missing/duplicate/reused receipt")
    output = []
    for case, method in zip(frozen.cases, frozen.predicted_methods, strict=True):
        row = index[case.case_id]
        if row.case != case:
            raise ValueError("frozen task changed")
        actual = next((o for o in row.outcomes if o.method == method), None) if method else None
        if method is not None and actual is None:
            raise ValueError("selected method was not executed")
        output.append(
            {
                "case": case.case_id,
                "method": method,
                "outcome": "abstained"
                if method is None
                else "unknown"
                if actual.passed is None
                else "pass"
                if actual.passed
                else "fail",
                "receipt": row.receipt,
                "elapsed_us": actual.elapsed_us if actual else None,
            }
        )
    return {
        "rows": tuple(output),
        "samples": len(output),
        "passed": sum(x["outcome"] == "pass" for x in output),
        "failed": sum(x["outcome"] == "fail" for x in output),
        "unknown": sum(x["outcome"] == "unknown" for x in output),
        "abstained": sum(x["outcome"] == "abstained" for x in output),
        "policy_changed": False,
    }


def stage_skill_candidate(
    graph: SkillGraph, book: RuleBook, *, skill_id, version, source_question_id, authorized: bool
):
    """Prepare a non-executable artifact as a candidate; never verify or promote."""
    if authorized is not True or not isinstance(graph, SkillGraph):
        raise PermissionError("existing skill governance required")
    if not book.rules:
        raise ValueError("empty rulebook")
    return graph.candidate(
        skill_id=skill_id,
        version=version,
        scope="skill",
        artifact=json.dumps(asdict(book), sort_keys=True, ensure_ascii=False),
        source_question_id=source_question_id,
        statement="independent strategy rule candidate",
    )
