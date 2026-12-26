"""Preserve real development-replay evidence without invoking a model."""

import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "arm,route,literal", (("baseline", 7, 12), ("candidate", 14, 13), ("v2", 14, 14), ("v3", 14, 14), ("v4", 14, 12))
)
def test_intent_transition_report_replays(arm, route, literal):
    root = Path(__file__).resolve().parents[2]
    path = root / "docs" / "evaluation"
    result = subprocess.run(
        [sys.executable, "examples/score_intent_transition.py", str(path / f"intent-transition-{arm}-16.jsonl")],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    report = json.loads(result.stdout)
    expected = json.loads((path / f"intent-transition-{arm}-score.json").read_text(encoding="utf-8"))
    assert report == expected
    assert report["intent_passed"] == route and report["literal_cases"]["passed_cases"] == literal
    assert report["human_quality"] == "unassessed"
