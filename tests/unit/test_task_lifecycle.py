from pathlib import Path

import pytest

from agh_cgk.composition import Contract, Pipeline, ablate, plans
from agh_cgk.tasks import Task, TaskLedger


def edge(before, after):
    return Contract(frozenset(before), frozenset(after))


def test_diamond_and_shortcut():
    ops = {
        "a": edge("x", "a"),
        "b": edge("x", "b"),
        "join": edge("ab", "z"),
        "fast": edge("x", "z"),
        "unused": edge("x", "d"),
    }
    options = list(plans(ops, frozenset("x"), frozenset("z")))
    assert options[0] == ("fast",)
    assert ("b", "a", "join") in options
    assert all("unused" not in option for option in options)


def test_missing_and_circular_dependencies():
    ops = {"a": edge("b", "a"), "b": edge("a", "b")}
    assert not list(plans(ops, frozenset(), frozenset("a")))
    with pytest.raises(ValueError):
        list(plans(ops, frozenset("a"), frozenset("a")))


def test_ablation_requires_passing_control():
    plan = Pipeline(("a", "b"))
    assert ablate(plan, ["s"], lambda _, steps: "a" in steps) == {"a": "s", "b": None}
    with pytest.raises(ValueError):
        ablate(plan, ["s"], lambda *_: False)


PAIR = ("p", "g", "old", "new")


def verified(db):
    for i in (0, 4):
        db.review(*PAIR, [(str(j), False, True) for j in range(i, i + 4)])


def test_monitor_lifecycle(tmp_path):
    db = TaskLedger(tmp_path / "log")
    with pytest.raises(ValueError):
        db.performance(*PAIR)
    verified(db)

    def observe(sample, a, b):
        return db.monitor(Task("p", "g", sample), "old", "new", baseline=a, candidate=b)

    with pytest.raises(ValueError):
        observe("1", True, False)
    assert observe("loss", True, False) == "new"
    for i in range(5):
        assert observe(f"tie{i}", False, False) == ("new" if i < 1 else None)
    assert observe("late", True, False) is None
    assert db.performance(*PAIR)["joint_failures"] == 5
    assert observe("late2", True, False) == "old"
    assert TaskLedger(db.path).performance(*PAIR)["recommended"] == "old"
    with pytest.raises(ValueError, match="retired"):
        observe("again", False, True)
    db.forget("p")
    verified(db)
    assert db.performance(*PAIR)["samples"] == 0


def test_monitor_isolation(tmp_path):
    db = TaskLedger(tmp_path / "log")
    verified(db)
    task = Task("p", "g", "fresh")
    db.monitor(task, "old", "new", baseline=False, candidate=True)
    assert db.performance(*PAIR)["wins"] == 1
    with pytest.raises(ValueError):
        db.monitor(task, "old", "new", baseline=True, candidate=False)
    with pytest.raises(ValueError):
        db.record(Task("p", "other", "fresh"), "x", passed=True)
    with pytest.raises(ValueError):
        db.review("p", "other", "old", "new", [(s, False, True) for s in ("a", "b", "c", "fresh")])
    db.record(Task("q", "g", "fresh"), "x", passed=True)


def test_sensor_example(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from task_lifecycle import run

    steps, probes, states, report = run(tmp_path / "db")
    assert steps == ("split", "clean", "average", "volts")
    assert all(probes.values())
    assert states == ["pending", "eligible"]
    assert report["regressions"] == 2 and report["recommended"] == "passthrough-v1"
