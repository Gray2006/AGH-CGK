from pathlib import Path

import pytest

from agh_cgk.tasks import Task, TaskLedger


@pytest.fixture
def ledger(tmp_path):
    db = TaskLedger(tmp_path / "tasks.sqlite")
    for sample in ("first", "second", "control"):
        ok = sample == "control"
        db.record(Task("p", "g", sample), "base", passed=ok, problem=None if ok else "wrong")
    return db


def compose(db, evaluate, **kwargs):
    return db.compose("p", "g", "base", "wrong", operations=["b", "a"], evaluate=evaluate, **kwargs)


def test_counterexample_and_order(ledger):
    calls = []

    def evaluate(sample, steps):
        calls.append((sample, steps))
        return steps == ("b", "a") or (steps == ("a",) and sample != "control")

    result = compose(ledger, evaluate)
    assert result.candidate.steps == ("b", "a")
    assert result.tested == 4 and not result.exhausted
    assert result.counterexamples == ("control",)
    assert calls[3] == ("control", ("b",))
    assert compose(ledger, evaluate, budget=3).exhausted
    assert compose(ledger, lambda *_: False).candidate is None


def test_review_rejects_reuse_and_blocks_reproposal(ledger):
    result = compose(ledger, lambda *_: True)
    key = result.candidate.strategy
    batch = [(str(i), False, i != 2) for i in range(4)]
    with pytest.raises(ValueError, match="discovery"):
        ledger.review("p", "g", "base", key, [*batch[:3], ("first", False, True)])
    assert ledger.review("p", "g", "base", key, batch) == "rejected"
    assert compose(TaskLedger(ledger.path), lambda *_: True).candidate.steps == ("b",)


@pytest.mark.parametrize(
    "scope", [("other", "g", "base", "wrong"), ("p", "g", "base", "other"), ("p", "other", "base", "wrong")]
)
def test_scope(ledger, scope):
    with pytest.raises(ValueError, match="failures"):
        ledger.compose(*scope, operations=["a"], evaluate=lambda *_: True)


def test_validation(ledger):
    with pytest.raises(ValueError, match="boolean"):
        compose(ledger, lambda *_: 1)
    with pytest.raises(ValueError):
        compose(ledger, lambda *_: True, budget=True)
    with pytest.raises(ValueError):
        ledger.compose("p", "g", "base", "wrong", operations=["a", "a"], evaluate=lambda *_: True)
    ledger.forget("p")
    with pytest.raises(ValueError, match="failures"):
        compose(ledger, lambda *_: True)


def test_non_dialogue_tasks(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from compose_tasks import run

    assert list(run(tmp_path / "example")) == [
        (("sum-v1", "filter-v1"), ["pending", "eligible"]),
        (("drop-missing-v1", "scale-v1"), ["pending", "eligible"]),
    ]


def test_three_step_search_and_control_requirement(tmp_path):
    db = TaskLedger(tmp_path / "three")
    for i in range(2):
        db.record(Task("p", "g", str(i)), "base", passed=False, problem="wrong")
    with pytest.raises(ValueError, match="control"):
        compose(db, lambda *_: True)
    db.record(Task("p", "g", "ok"), "base", passed=True)
    result = db.compose(
        "p", "g", "base", "wrong", operations=["c", "a", "b"], evaluate=lambda sample, steps: steps == ("c", "b", "a")
    )
    assert result.tested == 15 and result.candidate.steps == ("c", "b", "a")
