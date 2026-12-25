"""Examples index: offline dialogue scenarios remain runnable with zero tokens."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_dialogue_scenarios_example_runs_offline(monkeypatch, capsys):
    spec = importlib.util.spec_from_file_location("relation_scenarios", ROOT / "examples" / "relation_scenarios.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["relation_scenarios"] = module
    spec.loader.exec_module(module)
    assert module.main() == 0
    out = capsys.readouterr().out
    assert "s1_debug_failure" in out
    assert "s5_cjk_concern" in out
    assert '"verify": true' in out
