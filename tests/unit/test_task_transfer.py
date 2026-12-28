from pathlib import Path

import pytest

from agh_cgk.tasks import Task, TaskLedger


def batch(prefix, ties=0):
    return [(f"{prefix}-{i}", i < ties, True) for i in range(4)]


@pytest.fixture
def log(tmp_path):
    ledger = TaskLedger(tmp_path / "ledger")
    for i in range(2):
        for goal in ("source", "target"):
            ledger.record(Task("p", goal, f"{goal}-{i}"), "a", passed=False, problem="order")
        ledger.record(Task("p", "source", f"success-{i}"), "b", passed=True)
    return ledger


def suggest(log):
    return log.propose_transfer("p", "target", "a", "order", allowed={"b"})


def test_transfer_requires_two_successful_source_batches(log):
    assert not suggest(log)
    assert log.review("p", "source", "a", "b", batch("one")) == "pending"
    assert not log.propose("p", "source")
    assert not suggest(log)
    assert log.review("p", "source", "a", "b", batch("two", 2)) == "rejected"
    assert not suggest(log)
    assert not log.propose("p", "source")


def test_transfer_scope_and_new_review(log):
    for prefix in ("one", "two"):
        log.review("p", "source", "a", "b", batch(prefix))
    assert suggest(TaskLedger(log.path)) == ("a", "b", "order", "source")
    for project, problem, allowed in (("q", "order", {"b"}), ("p", "unit", {"b"}), ("p", "order", {"c"})):
        assert not log.propose_transfer(project, "target", "a", problem, allowed=allowed)
    for prefix in ("one", "success"):
        with pytest.raises(ValueError):
            log.review("p", "target", "a", "b", batch(prefix))
    with pytest.raises(ValueError):
        log.record(Task("p", "target", "two-0"), "a", passed=True)
    assert log.review("p", "target", "a", "b", batch("new")) == "pending"
    assert not suggest(log)
    assert log.review("p", "target", "a", "b", batch("last", 3)) == "rejected"
    assert not suggest(log)
    log.forget("p")
    assert not suggest(log)


def test_local_failure_blocks_transfer(log):
    for prefix in ("one", "two"):
        log.review("p", "source", "a", "b", batch(prefix))
    log.record(Task("p", "target", "different"), "b", passed=False, problem="unit")
    assert not suggest(log)


def test_repo_release_order(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from version_transfer import run

    assert run(tmp_path / "versions") == [("pending", 0, 4), ("eligible", 1, 4)]


def test_legacy_overlapping_review_ids_block_transfer(log):
    for prefix in ("one", "two"):
        log.review("p", "source", "a", "b", batch(prefix))
    # Older ledgers scoped review IDs to individual goals.
    with log._db() as db:
        db.execute("UPDATE attempts SET sample='one-0' WHERE sample='target-0'")
    assert not suggest(log)


def test_retired_transfer_source_is_excluded(log):
    for prefix in ("one", "two"):
        log.review("p", "source", "a", "b", batch(prefix))
    assert suggest(log)
    for sample in ("drift1", "drift2"):
        log.monitor(Task("p", "source", sample), "a", "b", baseline=True, candidate=False)
    assert not suggest(log)
