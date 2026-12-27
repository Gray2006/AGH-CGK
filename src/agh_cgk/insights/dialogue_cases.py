"""Small opt-in acceptance rubric for known synthetic dialogue cases.

A host supplies explicit bounded literal constraints on a known input. The
result is a mechanical check, not an emotion detector or a naturalness judge.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from .dialogue_compare import DialogueRun


@dataclass(frozen=True)
class CaseRule:
    turn: int
    case_id: str
    query: str
    required_groups: tuple[tuple[str, ...], ...] = ()
    forbidden: tuple[str, ...] = ()
    exact_reply: str | None = None
    zero_calls: bool = False

    def __post_init__(self):
        if type(self.turn) is not int or self.turn < 1:
            raise ValueError("case turn must be a positive integer")
        if not isinstance(self.case_id, str) or not re.fullmatch(r"[a-z0-9_-]{1,64}", self.case_id):
            raise ValueError("case ID must be short ASCII")
        if not isinstance(self.query, str) or not self.query or len(self.query) > 4096:
            raise ValueError("case query must be nonempty and bounded")
        if (
            not isinstance(self.required_groups, tuple)
            or len(self.required_groups) > 8
            or any(not isinstance(group, tuple) or not 1 <= len(group) <= 16 for group in self.required_groups)
            or not isinstance(self.forbidden, tuple)
            or len(self.forbidden) > 32
        ):
            raise ValueError("case rules must use bounded tuples")
        if any(
            not isinstance(term, str) or not 1 <= len(term) <= 128 for group in self.required_groups for term in group
        ):
            raise ValueError("required terms must be bounded literals")
        if any(not isinstance(term, str) or not 1 <= len(term) <= 128 for term in self.forbidden):
            raise ValueError("forbidden terms must be bounded literals")
        if self.exact_reply is not None and (not isinstance(self.exact_reply, str) or len(self.exact_reply) > 4096):
            raise ValueError("exact reply must be bounded")
        if type(self.zero_calls) is not bool:
            raise ValueError("zero_calls must be boolean")
        if not (self.required_groups or self.forbidden or self.exact_reply is not None or self.zero_calls):
            raise ValueError("empty case rule is not meaningful")


def assess_cases(run: DialogueRun, cases: tuple[CaseRule, ...], *, allow_subset: bool = False) -> dict[str, Any]:
    """Evaluate only clearly identified cases, reporting coverage and failed constraints."""
    if not cases or len(cases) > 512 or len({c.case_id for c in cases}) != len(cases):
        raise ValueError("provide a bounded set of unique case IDs")
    findings = []
    missing = []
    for case in cases:
        if case.turn > len(run.rows):
            if not allow_subset:
                raise ValueError(f"case {case.case_id} missing from run")
            missing.append(case.case_id)
            continue
        row = run.rows[case.turn - 1]
        if row["query"] != case.query:
            raise ValueError(f"case input mismatch at turn {case.turn}")
        reply = row["reply"].casefold()
        failures = []
        for n, alternatives in enumerate(case.required_groups, 1):
            if not any(term.casefold() in reply for term in alternatives):
                failures.append(f"required_group_{n}")
        if any(term.casefold() in reply for term in case.forbidden):
            failures.append("forbidden_literal")
        if case.exact_reply is not None and row["reply"] != case.exact_reply:
            failures.append("exact_reply")
        if case.zero_calls and (row["model_calls"] or row["input_tokens"] or row["output_tokens"]):
            failures.append("zero_call")
        findings.append({"case": case.case_id, "turn": case.turn, "passed": not failures, "failed_checks": failures})
    return {
        "total_cases": len(cases),
        "covered_cases": len(findings),
        "passed_cases": sum(item["passed"] for item in findings),
        "flagged_cases": sum(not item["passed"] for item in findings),
        "missing_cases": missing,
        "cases": findings,
        "human_quality": "unassessed",
        "note": (
            "Literal constraints are limited synthetic acceptance checks. "
            "Synonyms, false positives and false negatives must be reviewed separately. "
            "Never compare scores with different coverage."
        ),
    }
