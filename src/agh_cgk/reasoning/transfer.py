"""Offline transfer of symbolic rules with explicit vocabulary alignment and target-domain checks."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from .chain import SymbolicRule, apply_rules


@dataclass(frozen=True)
class RuleReview:
    rules: tuple[SymbolicRule, ...]
    failed_cases: tuple[int, ...]
    untested_rules: tuple[str, ...]


def _derive(facts, rules):
    trace = apply_rules(set(facts), rules, max_rounds=len(rules))
    return set(facts) | {step["conclusion"] for step in trace}


def review_transfer(
    rules: Sequence[SymbolicRule],
    alignment: Mapping[str, str],
    goal: str,
    cases: Sequence[tuple[set[str], bool]],
) -> RuleReview:
    """Translate structure only. Release a candidate only when every rule matters to a positive example."""
    if not 1 <= len(rules) <= 32 or not 2 <= len(cases) <= 128:
        raise ValueError("expected 1..32 rules and 2..128 target cases")
    if len({r.rule_id for r in rules}) != len(rules) or any(not r.premise for r in rules):
        raise ValueError("expected distinct rule IDs and nonempty premises")
    symbols = {s for rule in rules for s in (*rule.premise, rule.conclusion)}
    if set(alignment) != symbols or any(not isinstance(v, str) or not v.strip() for v in alignment.values()):
        raise ValueError("expected a complete symbol mapping")
    if len(set(alignment.values())) != len(symbols):
        raise ValueError("ambiguous target symbol")
    mapped = tuple(
        SymbolicRule(r.rule_id, tuple(alignment[s] for s in r.premise), alignment[r.conclusion], r.weight)
        for r in rules
    )
    outputs = {r.conclusion for r in mapped}
    inputs = set(alignment.values()) - outputs
    if goal not in outputs or any(type(label) is not bool or not facts <= inputs for facts, label in cases):
        raise ValueError("target cases must contain only input facts and a boolean label")
    if {label for _, label in cases} != {True, False}:
        raise ValueError("both positive and negative examples are required")
    failed = []
    necessary = set()
    for index, (facts, label) in enumerate(cases):
        matched = goal in _derive(facts, mapped)
        if matched != label:
            failed.append(index)
        elif matched:
            for i, rule in enumerate(mapped):
                if rule.rule_id not in necessary and goal not in _derive(facts, mapped[:i] + mapped[i + 1 :]):
                    necessary.add(rule.rule_id)
    untested = tuple(r.rule_id for r in mapped if r.rule_id not in necessary)
    return RuleReview(() if failed or untested else mapped, tuple(failed), untested)


def compare_interventions(
    rules: Sequence[SymbolicRule],
    facts: set[str],
    changes: Mapping[str, bool],
) -> dict[str, list[str]]:
    """Recompute all derived conclusions from changed base facts, including loss of support."""
    inputs = {p for r in rules for p in r.premise} - {r.conclusion for r in rules}
    if not facts <= inputs or not changes.keys() <= inputs or any(type(v) is not bool for v in changes.values()):
        raise ValueError("only base facts can be changed")
    after = set(facts)
    for name, value in changes.items():
        if value:
            after.add(name)
        else:
            after.discard(name)
    original = _derive(facts, rules) - facts
    revised = _derive(after, rules) - after
    return {
        "gained": sorted(revised - original),
        "lost": sorted(original - revised),
        "retained": sorted(original & revised),
    }
