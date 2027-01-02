"""Narrow host-specified draft action checks, not a semantic oracle."""

import re
from dataclasses import dataclass

from ..runtime.budget import _identifier


def _phrases(values, *, allow_empty=False):
    if type(values) is not tuple or not (0 if allow_empty else 1) <= len(values) <= 8:
        raise ValueError("bounded typed phrase alternatives required")
    for p in values:
        _identifier(p)
    if len(set(values)) != len(values):
        raise ValueError("duplicate literal alternative")


@dataclass(frozen=True)
class RequiredClause:
    """Each phrase group must occur in one clause; host owns the contract."""

    label: str
    actor: tuple[str, ...]
    action: tuple[str, ...]
    target: tuple[str, ...] = ()

    def __post_init__(self):
        _identifier(self.label)
        _phrases(self.actor)
        _phrases(self.action)
        _phrases(self.target, allow_empty=True)


@dataclass(frozen=True)
class DraftEvidence:
    clauses: tuple[RequiredClause, ...] = ()
    required_groups: tuple[tuple[str, ...], ...] = ()
    forbidden_literals: tuple[str, ...] = ()
    forbidden_assertions: tuple[str, ...] = ()

    def __post_init__(self):
        if (
            type(self.clauses) is not tuple
            or len(self.clauses) > 8
            or any(type(c) is not RequiredClause for c in self.clauses)
        ):
            raise ValueError("bounded action clause contract")
        if len({c.label for c in self.clauses}) != len(self.clauses):
            raise ValueError("duplicate action label")
        if type(self.required_groups) is not tuple or len(self.required_groups) > 8:
            raise ValueError("bounded required groups")
        for group in self.required_groups:
            _phrases(group)
        _phrases(self.forbidden_literals, allow_empty=True)
        _phrases(self.forbidden_assertions, allow_empty=True)


def check_draft_evidence(contract: DraftEvidence, text: str, *, authorized: bool):
    if authorized is not True or type(contract) is not DraftEvidence or type(text) is not str:
        raise PermissionError("explicit host-specified draft evidence required")
    if len(text) > 8192:
        return {"eligible": False, "missing_clauses": (), "missing_groups": (), "conflicts": ("bounded_draft",)}
    clauses = re.split(r"[，,。！？!?；;\n]+", text)
    missing_clauses = []
    for c in contract.clauses:
        if not any(
            any(a in part for a in c.actor)
            and any(a in part for a in c.action)
            and (not c.target or any(a in part for a in c.target))
            for part in clauses
        ):
            missing_clauses.append(c.label)
    missing_groups = [i for i, p in enumerate(contract.required_groups) if not any(a in text for a in p)]
    conflicts = [p for p in contract.forbidden_literals if p in text]
    for phrase in contract.forbidden_assertions:
        # Respect only the explicitly adjacent simple negations below.
        # This is not general negation/quotation parsing.
        for m in re.finditer(re.escape(phrase), text):
            prefix = text[max(0, m.start() - 3) : m.start()]
            if not prefix.endswith(("不是", "并非", "并不是")):
                conflicts.append(phrase)
                break
    return {
        "eligible": not missing_clauses and not missing_groups and not conflicts,
        "missing_clauses": tuple(missing_clauses),
        "missing_groups": tuple(missing_groups),
        "conflicts": tuple(sorted(set(conflicts))),
    }
