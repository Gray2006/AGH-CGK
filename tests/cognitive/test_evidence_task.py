import hashlib
import json
import sqlite3

import pytest
from test_kernel import create

from agh_cgk.cognitive.decision import Claim, Perspective
from agh_cgk.cognitive.experience import Trial
from agh_cgk.cognitive.planner import Step
from agh_cgk.cognitive.world import Fact
from agh_cgk.runtime.budget import LeaseConflict


def test_local_file_task_decision_correction_dispatch_and_experience(tmp_path):
    data = tmp_path / "report.json"
    data.write_text(json.dumps({"items": ["a", "b"]}))
    original = hashlib.sha256(data.read_bytes()).hexdigest()
    k = create(tmp_path / "kernel")
    old = Fact("file-v1", "private", "report", "sha256", "local", original, "operator", 1, 1)
    k.observe_fact(old, authorized=True)
    claim = Claim(old.slot, original, ("file-v1",))
    recommendation = k.recommend(
        (Perspective("verified-read", "verify file", (claim,), 9500, True),),
        effective_ms=2,
        known_ms=2,
        authorized=True,
    )
    assert recommendation["state"] == "recommended" and not recommendation["external_action_authorized"]
    k.plan("old-task", (Step("check"),), authorized=True)
    k.bind_step_evidence("old-task", "check", (claim,), authorized=True)
    with pytest.raises(LeaseConflict, match="guarded dispatch"):
        k.dispatch("old-task", "check", authorized=True)
    with pytest.raises(PermissionError):
        k.dispatch_with_evidence("old-task", "check", effective_ms=2, known_ms=2, authorized=False)
    data.write_text(json.dumps({"items": ["a", "b", "c"]}))
    latest = hashlib.sha256(data.read_bytes()).hexdigest()
    new = Fact("file-v2", "private", "report", "sha256", "local", latest, "operator", 3, 3, replaces="file-v1")
    k.observe_fact(new, authorized=True)
    assert (
        k.recommend((Perspective("old", "old", (claim,), 9500, True),), effective_ms=4, known_ms=4, authorized=True)[
            "state"
        ]
        == "deferred"
    )
    with pytest.raises(LeaseConflict, match="guard evidence changed"):
        k.dispatch_with_evidence("old-task", "check", effective_ms=4, known_ms=4, authorized=True)
    assert k.task_status("old-task", authorized=True)["steps"]["check"][0] == "pending"
    new_claim = Claim(new.slot, latest, ("file-v2",))
    assert (
        k.recommend(
            (Perspective("new", "read corrected file", (new_claim,), 9500, True),),
            effective_ms=4,
            known_ms=4,
            authorized=True,
        )["winner"]
        == "new"
    )
    k.plan("new-task", (Step("check"), Step("count", ("check",), "compute")), authorized=True)
    digest = k.bind_step_evidence("new-task", "check", (new_claim,), authorized=True)
    assert k.bind_step_evidence("new-task", "check", (new_claim,), authorized=True) == digest
    with pytest.raises(LeaseConflict, match="immutable"):
        k.bind_step_evidence("new-task", "check", (claim,), authorized=True)
    ticket = k.dispatch_with_evidence("new-task", "check", effective_ms=4, known_ms=4, authorized=True)
    assert ticket["guard_digest"] == digest
    # This actual host-owned local read is separate from the framework dispatch.
    output = json.loads(data.read_text())
    assert hashlib.sha256(data.read_bytes()).hexdigest() == latest
    k.settle_step("new-task", "check", success=True, receipt="file-sha-" + latest, verified=True, authorized=True)
    k.dispatch("new-task", "count", authorized=True)
    assert len(output["items"]) == 3
    trial = Trial("actual-count", "private", "file", "guarded", "v1", "case1", True, "pass", 0, 1)
    settled = k.settle_step_with_trial("new-task", "count", trial, success=True, verified=True, authorized=True)
    assert settled == {"settled": True, "trial_recorded": True, "reason": None}
    assert k.settle_step_with_trial("new-task", "count", trial, success=True, verified=True, authorized=True) == {
        "settled": False,
        "trial_recorded": False,
        "reason": None,
    }
    assert k.task_status("new-task", authorized=True)["steps"]["count"][0] == "succeeded"
    assert k.budget.snapshot()["remaining_tokens"] == 1000
    with sqlite3.connect(tmp_path / "kernel") as db:
        assert db.execute(
            "SELECT checked_effective,checked_known FROM cognitive_step_guards WHERE plan='new-task'"
        ).fetchone() == (4, 4)
        assert db.execute(
            "SELECT checked_effective,checked_known FROM cognitive_step_guards WHERE plan='old-task'"
        ).fetchone() == (None, None)


def test_guard_tampering_fails_closed(tmp_path):
    k = create(tmp_path / "kernel")
    fact = Fact("e", "private", "sub", "rel", "ctx", "v", "s", 1, 1)
    k.observe_fact(fact, authorized=True)
    k.plan("task", (Step("step"),), authorized=True)
    k.bind_step_evidence("task", "step", (Claim(fact.slot, "v", ("e",)),), authorized=True)
    with sqlite3.connect(tmp_path / "kernel") as db:
        db.execute("UPDATE cognitive_step_guards SET claims='[]'")
    with pytest.raises(LeaseConflict, match="invalid guard"):
        k.dispatch_with_evidence("task", "step", effective_ms=2, known_ms=2, authorized=True)
    assert k.task_status("task", authorized=True)["steps"]["step"][0] == "pending"


def test_guard_cannot_use_earlier_known_snapshot(tmp_path):
    k = create(tmp_path / "kernel")
    fact = Fact("e", "private", "sub", "rel", "ctx", "v", "s", 1, 1)
    k.observe_fact(fact, authorized=True)
    k.plan("task", (Step("step"),), authorized=True)
    k.bind_step_evidence("task", "step", (Claim(fact.slot, "v", ("e",)),), authorized=True)
    k.observe_fact(Fact("e2", "private", "sub", "rel", "ctx", "new", "s", 3, 3, replaces="e"), authorized=True)
    with pytest.raises(LeaseConflict, match="historical snapshot"):
        k.dispatch_with_evidence("task", "step", effective_ms=2, known_ms=2, authorized=True)
    with pytest.raises(ValueError, match="future effective"):
        k.dispatch_with_evidence("task", "step", effective_ms=4, known_ms=3, authorized=True)


def test_trial_conflict_rolls_back_step_and_later_invalidation_marks_unknown(tmp_path):
    k = create(tmp_path / "kernel")
    k.plan("job", (Step("read"), Step("compute", ("read",))), authorized=True)
    k.dispatch("job", "read", authorized=True)
    k.settle_step("job", "read", success=True, receipt="read-r", verified=True, authorized=True)
    k.dispatch("job", "compute", authorized=True)
    trial = Trial("compute-r", "private", "family", "strategy", "v1", "s1", True, "pass", 0, 1)
    # Existing unrelated same strategy/sample forces a transaction rollback.
    k.record_trial(
        Trial("other-r", "private", "family", "strategy", "v1", "s1", True, "pass", 0, 1),
        independently_verified=True,
        authorized=True,
    )
    with pytest.raises(LeaseConflict):
        k.settle_step_with_trial("job", "compute", trial, success=True, verified=True, authorized=True)
    assert k.task_status("job", authorized=True)["steps"]["compute"][0] == "dispatched"
    correct = Trial("compute-r", "private", "family", "strategy", "v1", "s2", True, "pass", 0, 1)
    assert k.settle_step_with_trial("job", "compute", correct, success=True, verified=True, authorized=True)[
        "trial_recorded"
    ]
    assert k.capability("family", "strategy", "v1", authorized=True)["passed"] == 2
    k.invalidate_step("job", "read", authorized=True)
    after = k.capability("family", "strategy", "v1", authorized=True)
    assert after["passed"] == 1 and after["unknown"] == 1
    assert (
        k.settle_step_with_trial("job", "compute", correct, success=True, verified=True, authorized=True)["reason"]
        == "stale_step"
    )
