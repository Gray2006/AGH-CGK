import sqlite3

import pytest

from agh_cgk.experiments import Design, shared_effects
from agh_cgk.tasks import Task, TaskLedger

GRID = Design((("unit", ("V", "mV")), ("count", (1, 2)), ("tag", ("", "ok"))))


def test_resume_and_replicate(tmp_path):
    path = tmp_path / "db"
    seen = []

    def judge(case):
        seen.append(case)
        return case["unit"] == "V"

    scope = ("p", "measure", "v1", "a")
    pending = TaskLedger(path).experiment(*scope, GRID, judge, budget=2)
    assert len(seen) == 2 and all(x.direction == "insufficient" for x in pending)
    db = TaskLedger(path)
    rows = db.experiment(*scope, GRID, judge)
    assert len(seen) == 8
    assert db.experiment(*scope, GRID, judge) == rows and len(seen) == 8
    assert rows[-1].losses == 4 and rows[-1].direction == "hurts"
    second = db.experiment("p", "measure", "v1", "b", GRID, judge)
    assert shared_effects({"a": rows, "b": second}) == (("unit", "V", "mV", "hurts"),)
    assert not shared_effects({"a": rows})
    with pytest.raises(ValueError, match="separate goal"):
        db.experiment("p", "measure", "v2", "a", GRID, judge)
    db.forget("p")
    db.experiment(*scope, GRID, judge, budget=1)
    assert len(seen) == 17


def test_conflicting_effects_and_holdout(tmp_path):
    db = TaskLedger(tmp_path / "db")
    rows = db.experiment("p", "g", "s", "data", GRID, lambda c: (c["count"] == 1) == (c["unit"] == "V"))
    assert rows[-1].direction == "mixed" and rows[-1].gains == rows[-1].losses == 2
    sample = GRID.sample("data", next(GRID.cases()))
    with pytest.raises(ValueError, match="discovery"):
        db.review("p", "different", "a", "b", [(sample, False, True)] * 4)
    db.review("p", "other", "a", "b", [(GRID.sample("reserved", c), False, True) for c in list(GRID.cases())[:4]])
    with pytest.raises(ValueError, match="held-out"):
        db.experiment("p", "g", "s", "reserved", GRID, lambda _: pytest.fail("leaked"))


def test_interruption_and_reordered_axes(tmp_path):
    db = TaskLedger(tmp_path / "db")
    calls = []

    def judge(case):
        calls.append(case)
        return True if len(calls) != 3 else 1

    with pytest.raises(ValueError, match="boolean"):
        db.experiment("p", "g", "s", "d", GRID, judge)
    db.experiment("p", "g", "s", "d", Design(GRID.axes[::-1]), judge)
    assert len(calls) == 9 and calls[2] == calls[3]


@pytest.mark.parametrize(
    "axes",
    [
        (),
        (("x", (1, True)),),
        (("x", ("x", "x")),),
        (("x", (1, 2)), ("x", (3, 4))),
        (("x", tuple(range(32))), ("z", tuple(range(17)))),
        (("x", ("a",)),),
    ],
)
def test_design_limits(axes):
    with pytest.raises(ValueError):
        Design(axes)


def test_policy_drift_and_legacy_schema(tmp_path):
    path = tmp_path / "legacy"
    with sqlite3.connect(path) as conn:
        conn.execute(
            "CREATE TABLE facts(project TEXT,subject TEXT,relation TEXT,"
            "value TEXT,source TEXT,at INTEGER,PRIMARY KEY(project,subject,relation,at))"
        )
        conn.execute("INSERT INTO facts VALUES('p','U1','V','3','spec',1)")
    db = TaskLedger(path)
    assert db.recall("p", "U1", "V", as_of=2).value == "3"

    def add(i, fixed, adaptive):
        db.record_costs("p", "f", str(i), independent=10, fixed=fixed, adaptive=adaptive)

    for i in range(4):
        assert db.policy("p", "f")["transfer"] is False
        add(i, 5, 7)
    assert TaskLedger(path).policy("p", "f")["transfer"] is True
    assert db.policy("p", "other")["batches"] == 0
    with pytest.raises(sqlite3.IntegrityError):
        add(1, 1, 1)
    with pytest.raises(ValueError):
        add(5, True, 3)
    for i in range(4, 20):
        add(i, 12, 7)
    assert db.policy("p", "f") == {"transfer": "adaptive", "batches": 16, "calls": (160, 192, 112)}
    for i in range(20, 36):
        add(i, 10, 11)
    assert db.policy("p", "f")["transfer"] is False
    db.forget("p")
    assert db.policy("p", "f")["batches"] == 0


def test_strategy_isolation(tmp_path):
    db = TaskLedger(tmp_path / "db")
    sample = GRID.sample("d", next(GRID.cases()))
    db.record(Task("a", "g", sample), "s", passed=True)
    seen = []
    db.experiment("b", "g", "s", "d", GRID, lambda case: seen.append(case) is None)
    assert len(seen) == 8
