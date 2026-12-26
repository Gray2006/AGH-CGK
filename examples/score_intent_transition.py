"""Recompute the intent-transition fixture against fixed local routing expectations."""

from __future__ import annotations

import argparse
import json
from typing import Any

from agh_cgk.insights.dialogue_cases import assess_cases
from agh_cgk.insights.dialogue_compare import DialogueRun
from intent_transition_eval import CASES, INTENTS, SESSIONS


def assess(run: DialogueRun) -> dict[str, Any]:
    expected = [(session, query) for session, queries in enumerate(SESSIONS, 1) for query in queries]
    if [(row["session"], row["query"]) for row in run.rows] != expected:
        raise ValueError("full declared intent fixture inputs and sessions must match")
    findings = []
    for turn, intent in INTENTS.items():
        observed = run.rows[turn - 1].get("intent_diagnostics")
        if not isinstance(observed, dict):
            raise ValueError("missing local intent diagnostics")
        failures = []
        if observed.get("planner") != intent:
            failures.append("planner")
        if observed.get("advice_restricted") is not (intent == "listen"):
            failures.append("advice_restriction")
        move = observed.get("actual_move")
        if not isinstance(move, str) or not move.startswith(intent + "."):
            failures.append("actual_move")
        findings.append({"turn": turn, "passed": not failures, "failed_checks": failures})
    return {
        "fixture": "intent-transition-v1",
        "intent_cases": len(findings),
        "intent_passed": sum(case["passed"] for case in findings),
        "intent_findings": findings,
        "literal_cases": assess_cases(run, CASES),
        "human_quality": "unassessed",
        "note": "Local planner/diagnostic agreement and literal constraints are separate from human quality.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log")
    args = parser.parse_args()
    print(json.dumps(assess(DialogueRun.read(args.log)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
