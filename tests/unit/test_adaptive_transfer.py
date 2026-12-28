from pathlib import Path

import pytest

from agh_cgk.exploration import adaptive_point
from agh_cgk.tasks import Task, TaskLedger


def test_conflicting_sources_and_repeated_support():
    points = {1: True, 1024: False}
    a = ("a", {256: True, 257: False})
    b = ("b", {600: True, 601: False})
    assert adaptive_point(points, 1, 1024, [a, b]) == (512, "boundary", None)
    assert adaptive_point(points, 1, 1024, [a, b, ("c", a[1])]) == (257, "transfer", "a")
    points[257] = True
    assert adaptive_point(points, 1, 1024, [a, b, ("c", a[1])])[2] == "b"


def test_reverse_or_multiple_transitions_are_not_votes():
    points = {1: True, 1024: False}
    for history in ({512: False, 513: True}, {512: True, 513: False, 514: True}):
        assert adaptive_point(points, 1, 1024, [("a", history)])[1] == "boundary"


@pytest.mark.parametrize("limits,expected", [((120, 460, 820), 36), ((256, 256, 256), 28), ((1, 2, 3), 35)])
def test_resume_adaptive(tmp_path, limits, expected):
    tasks = dict(zip("abc", limits, strict=True))
    for _i in range(64):
        db = TaskLedger(tmp_path / "ledger")
        result = db.next_experiment(
            "p", "v", targets=frozenset(tasks), groups={}, low=1, high=1024, transfer="adaptive"
        )
        if not result:
            break
        ok = result.value <= tasks[result.goal]
        db.record(Task("p", result.goal, result.sample), "v", passed=ok, problem=None if ok else "rejected")
    assert _i == expected
    for name, value in tasks.items():
        assert db.boundaries("p", name, "v") == [(value, value + 1)]


def test_compare_modes(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from transfer_benchmark import compare

    assert compare([(120, 460, 820)])["calls"] == [36, 41, 36]


def test_bad_mode(tmp_path):
    with pytest.raises(ValueError):
        TaskLedger(tmp_path / "ledger").next_experiment(
            "p", "v", targets=frozenset("a"), groups={}, low=1, high=10, transfer="auto"
        )
