from pathlib import Path

import pytest

from agh_cgk.composition import subgoals
from agh_cgk.tasks import Task, TaskLedger


def record(db, probe, ok):
    db.record(Task("p", probe.goal, probe.sample), "v1", passed=ok, problem=None if ok else "limit")


def test_resume_and_forget(tmp_path):
    path = tmp_path / "log"
    seen = set()
    for _ in range(7):
        db = TaskLedger(path)
        probe = db.explore("p", "load", "v1", low=0, high=6)
        assert probe.value not in seen
        seen.add(probe.value)
        record(db, probe, probe.value != 3)
    assert not db.explore("p", "load", "v1", low=0, high=6)
    assert db.boundaries("p", "load", "v1") == [(2, 3), (3, 4)]
    assert not db.boundaries("p", "load", "v2")
    assert not db.boundaries("q", "load", "v1")
    with pytest.raises(ValueError, match="discovery"):
        db.review("p", "other", "a", "b", [(probe.sample, False, True)] * 4)
    db.forget("p")
    assert not db.boundaries("p", "load", "v1")


def test_shared_subgoals_and_cycle():
    goals = {"all": frozenset(["x", "y"]), "x": frozenset(["a", "b"]), "y": frozenset(["b", "c"])}
    assert subgoals(frozenset(["all"]), goals, frozenset(["a"])) == frozenset(["b", "c"])
    goals["b"] = frozenset(["x"])
    with pytest.raises(ValueError, match="cyclic"):
        subgoals(frozenset(["all"]), goals, frozenset())


@pytest.mark.parametrize("low,high", [(False, 2), (2, 1), (-1, 2), (0, 2**63)])
def test_invalid_limits(tmp_path, low, high):
    with pytest.raises(ValueError):
        TaskLedger(tmp_path / "db").explore("p", "g", "v1", low=low, high=high)


def test_transfer_advisory_only(tmp_path):
    db = TaskLedger(tmp_path / "db")
    for name in ("source", "dest"):
        for _ in range(2):
            probe = db.explore("p", name, "v1", low=1, high=2)
            record(db, probe, probe.value == 1 if name == "source" else True)
    assert db.boundaries("p", "source", "v1") == [(1, 2)]
    assert not db.boundaries("p", "dest", "v1")
    assert db.explore("p", "dest", "v1", low=1, high=8, sources=[("source", "v1")]).value == 8
    assert db.explore("p", "dest", "v1", low=1, high=8, sources=[("source", "v1")]).source is None


def test_engineering_probes(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from engineering_probes import run

    for enabled in (False, True):
        folder = tmp_path / str(enabled)
        folder.mkdir()
        results = run(folder, enabled)
        assert results["claim"] == ([(600, 601)], 12)
        assert results["fact"] == ([(256, 257)], 13 if enabled else 12)
        assert results["task"] == ([(256, 257)], 5 if enabled else 12)
