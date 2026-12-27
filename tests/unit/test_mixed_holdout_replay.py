"""Preserve independent fixture reports for unsuccessful candidates too."""

import json
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.mark.parametrize(
    "arm,cues,literals",
    (
        ("baseline", 5, 11),
        ("candidate", 11, 13),
        ("v2", 12, 10),
        ("v3", 12, 10),
        ("7b-baseline", 5, 12),
        ("7b-v3", 12, 13),
    ),
)
def test_mixed_holdout_report_replays_without_model(arm, cues, literals):
    root = Path(__file__).resolve().parents[2]
    path = root / "docs" / "evaluation"
    result = subprocess.run(
        [sys.executable, "examples/score_mixed_affect.py", str(path / f"mixed-affect-{arm}-16.jsonl")],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    report = json.loads(result.stdout)
    expected = json.loads((path / f"mixed-affect-{arm}-score.json").read_text(encoding="utf-8"))
    assert report == expected
    assert report["cue_passed"] == cues and report["literal_cases"]["passed_cases"] == literals
    assert report["human_quality"] == "unassessed"
