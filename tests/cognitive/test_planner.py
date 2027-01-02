from dataclasses import replace

import pytest

from agh_cgk.cognitive.planner import Step, TaskPlanner, critical_path
from agh_cgk.runtime.budget import LeaseConflict


def test_plan_restart_and_no_duplicate_effect(tmp_path):
    path = tmp_path / "plan.sqlite"
    plan = TaskPlanner(path)
    rows = (
        Step("gather", estimated_ms=20),
        Step("compute", ("gather",), "compute", 40),
        Step("report", ("compute",), "effect", 30),
        Step("other", estimated_ms=10),
    )
    digest = plan.create("job", "user", rows, authorized=True)
    assert critical_path(rows) == {"estimated_ms": 90, "steps": ("gather", "compute", "report")}
    assert set(plan.ready("job", "user")) == {"gather", "other"}
    plan.dispatch("job", "user", "gather", authorized=True)
    plan.settle("job", "user", "gather", success=True, receipt="r1", verified=True)
    plan.dispatch("job", "user", "compute", authorized=True)
    plan.settle("job", "user", "compute", success=True, receipt="r2", verified=True)
    with pytest.raises(PermissionError):
        plan.dispatch("job", "user", "report", authorized=False)
    plan.dispatch("job", "user", "report", authorized=True)
    plan = TaskPlanner(path)
    assert plan.create("job", "user", rows, authorized=True) == digest
    plan.mark_unknown("job", "user", "report", authorized=True)
    with pytest.raises(LeaseConflict):
        plan.dispatch("job", "user", "report", authorized=True)
    plan.settle("job", "user", "report", success=True, receipt="r3", verified=True)
    assert not plan.settle("job", "user", "report", success=True, receipt="r3", verified=True)
    assert plan.status("job", "user")["steps"]["report"] == ("succeeded", "r3")
    assert set(plan.ready("job", "user")) == {"other"}
    with pytest.raises(LeaseConflict):
        plan.ready("job", "another")


def test_invalidation_blocks_active_dependents(tmp_path):
    plan = TaskPlanner(tmp_path / "plan")
    rows = (Step("read"), Step("act", ("read",), "effect"), Step("follow", ("act",)))
    plan.create("job", "user", rows, authorized=True)
    plan.dispatch("job", "user", "read", authorized=True)
    plan.settle("job", "user", "read", success=True, receipt="r1", verified=True)
    plan.dispatch("job", "user", "act", authorized=True)
    assert set(plan.invalidate("job", "user", "read", authorized=True)) == {"read", "act", "follow"}
    plan.settle("job", "user", "act", success=True, receipt="r2", verified=True)
    assert plan.status("job", "user")["steps"]["act"] == ("stale", "r2")
    assert not plan.ready("job", "user")
    with pytest.raises(LeaseConflict):
        plan.dispatch("job", "user", "act", authorized=True)


def test_plan_cycle_and_frozen_identity(tmp_path):
    plan = TaskPlanner(tmp_path / "plan")
    with pytest.raises(ValueError):
        plan.create("j", "s", (Step("a", ("b",)), Step("b", ("a",))), authorized=True)
    s = Step("a")
    plan.create("j", "s", (s,), authorized=True)
    with pytest.raises(LeaseConflict):
        plan.create("j", "s", (replace(s, estimated_ms=1),), authorized=True)


def test_atomic_interrupted_recovery_refuses_live_or_unrelated_steps(tmp_path):
    p = TaskPlanner(tmp_path / "plan")
    p.create("j", "scope", (Step("a"), Step("b"), Step("other")), authorized=True)
    for name in ("a", "b"):
        p.dispatch("j", "scope", name, authorized=True)
    with pytest.raises(PermissionError):
        p.recover_interrupted("j", "scope", ("a",), worker_stopped=False, authorized=True)
    with pytest.raises(PermissionError):
        p.recover_interrupted("j", "scope", ("a",), worker_stopped=True, authorized=False)
    with pytest.raises(LeaseConflict):
        p.recover_interrupted("j", "scope", ("a", "other"), worker_stopped=True, authorized=True)
    with pytest.raises(LeaseConflict):
        p.recover_interrupted("j", "another", ("a",), worker_stopped=True, authorized=True)
    assert p.status("j", "scope")["steps"]["a"] == ("dispatched", None)
    assert p.recover_interrupted("j", "scope", ("a", "b"), worker_stopped=True, authorized=True) == ("a", "b")
    assert p.recover_interrupted("j", "scope", ("a", "b"), worker_stopped=True, authorized=True) == ()
    assert p.ready("j", "scope") == ("other",)
    assert p.status("j", "scope")["steps"]["b"] == ("unknown", None)
