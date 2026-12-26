"""Replay the held-out mixed-affect fixture, with separate cues and literal constraints."""

from __future__ import annotations

import argparse
import json
from typing import Any

from agh_cgk.insights.dialogue_cases import assess_cases
from agh_cgk.insights.dialogue_compare import DialogueRun
from mixed_affect_eval import CASES, READINGS, SESSIONS


def assess(run: DialogueRun) -> dict[str, Any]:
    expected = [(session, query) for session, queries in enumerate(SESSIONS, 1) for query in queries]
    if [(row["session"], row["query"]) for row in run.rows] != expected:
        raise ValueError("full independent holdout inputs and sessions must match")
    cues = []
    for turn, labels in READINGS.items():
        reading = run.rows[turn - 1].get("affective_reading") or {}
        reading = reading if isinstance(reading, dict) else {}
        expression = run.rows[turn - 1].get("expression")
        expression = expression if isinstance(expression, dict) else {}
        current = reading.get("current")
        valid = isinstance(current, list) and all(isinstance(item, str) for item in current)
        failures = [] if valid and sorted(current) == sorted(labels) else ["current_labels"]
        if turn in (1, 2, 6, 9, 10, 11) and (
            reading.get("relation") != "coexist" or expression.get("scene") != "mixed"
        ):
            failures.append("coexistence")
        if turn == 8 and (reading.get("relation") != "shift" or reading.get("earlier") != ["loneliness"]):
            failures.append("transition")
        if turn == 14 and reading.get("intent") != "preference":
            failures.append("preference")
        if turn in (3, 4, 15) and expression.get("scene") != "neutral":
            failures.append("neutral_scene")
        cues.append({"turn": turn, "passed": not failures, "failed_checks": failures})
    return {
        "fixture": "mixed-solitude-v1",
        "cue_cases": len(cues),
        "cue_passed": sum(case["passed"] for case in cues),
        "cue_findings": cues,
        "literal_cases": assess_cases(run, CASES),
        "human_quality": "unassessed",
        "note": "Fixed cue labels and literal groups are narrowly scoped checks, not a human quality rating.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log")
    args = parser.parse_args()
    print(json.dumps(assess(DialogueRun.read(args.log)), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
