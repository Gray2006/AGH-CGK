import hashlib
import sqlite3
from dataclasses import replace
from threading import Event, Thread

import pytest
from test_kernel import create

from agh_cgk.cognitive.decision import Claim, Perspective, decide
from agh_cgk.cognitive.planner import Step
from agh_cgk.cognitive.world import Fact, WorldLedger
from agh_cgk.runtime.budget import LeaseConflict


def perspective(name, fact, *, value=None, support=None, score=9000, evaluated=True):
    return Perspective(
        name, name + "-plan", (Claim(fact.slot, value or fact.value, support or (fact.event_id,)),), score, evaluated
    )


def test_agh_indexed_matches_reference_before_after_revisions(tmp_path):
    db = WorldLedger(tmp_path / "world")
    a = Fact("a", "private", "room", "location", "work", "east", "organizer", 1, 1)
    b = Fact(
        "b",
        "private",
        "route",
        "plan",
        "work",
        "east",
        "planner",
        1,
        1,
        kind="verified",
        dependencies=("a",),
        verifier="check",
        receipt="rb",
    )
    revised = replace(a, event_id="c", value="west", effective_ms=2, recorded_ms=4, replaces="a")
    for f in (a, b, revised):
        db.record(f, authorized=True)
    views = (
        perspective("valid", a),
        perspective("derived", b, score=8000),
        perspective("wrong", a, value="west", score=9999),
        perspective("unverified", a, evaluated=False),
    )
    for time in (1, 2, 4, 8):
        args = {"effective_ms": time, "known_ms": time, "authorized": True}
        old = decide(db, "private", views, **args)
        new = decide(db, "private", views, **args, indexed=True)
        assert new == old
    assert decide(db, "other", views, effective_ms=8, known_ms=8, authorized=True, indexed=True)["state"] == "deferred"
    db.withdraw("private", a.source, authorized=True)
    args = {"effective_ms": 8, "known_ms": 8, "authorized": True}
    assert decide(db, "private", views, **args, indexed=True) == decide(db, "private", views, **args)


def test_oversize_agh_snapshot_defers_as_one_batch(tmp_path):
    db = WorldLedger(tmp_path / "world")
    views = tuple(
        Perspective(
            f"view-{i}",
            "plan",
            tuple(Claim((f"s-{i}-{j}", "r", "c"), "x", (f"id-{i}-{j}",)) for j in range(8)),
            9000,
            True,
        )
        for i in range(9)
    )
    result = decide(db, "private", views, effective_ms=1, known_ms=1, authorized=True, indexed=True)
    assert result["state"] == "deferred" and result["winner"] is None
    assert len(result["rejected"]) == 9 and not result["external_action_authorized"]
    assert set(result["rejected"].values()) == {("evidence_slot_limit",)}


def test_large_world_local_benign_guarded_task_and_stale_recheck(tmp_path):
    path = tmp_path / "kernel"
    k = create(path)
    a = Fact("actual", "private", "file", "status", "work", "ready", "operator", 1, 1)
    k.observe_fact(a, authorized=True)
    with sqlite3.connect(path) as sql:
        sql.executemany(
            "INSERT INTO world_facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                (
                    f"extra-{i}",
                    "private",
                    f"unrelated-{i}",
                    "status",
                    "work",
                    "x",
                    f"src-{i}",
                    1,
                    1,
                    "observation",
                    "[]",
                    None,
                    None,
                    None,
                )
                for i in range(10001)
            ),
        )
    view = perspective("read", a)
    args = {"effective_ms": 2, "known_ms": 2, "authorized": True}
    assert k.recommend((view,), **args)["state"] == "deferred"
    new = k.recommend((view,), **args, indexed=True)
    assert new["state"] == "recommended" and new["winner"] == "read"
    assert not new["external_action_authorized"]
    k.plan("work", (Step("read"),), authorized=True)
    claim = view.claims[0]
    guard = k.bind_step_evidence("work", "read", (claim,), authorized=True)
    with pytest.raises(LeaseConflict):
        k.dispatch_with_evidence("work", "read", **args)
    k.observe_fact(
        replace(a, event_id="new", value="changed", effective_ms=3, recorded_ms=3, replaces=a.event_id), authorized=True
    )
    with pytest.raises(LeaseConflict):
        k.dispatch_with_evidence("work", "read", **args, indexed=True)
    with pytest.raises(LeaseConflict):
        k.dispatch_with_evidence("work", "read", effective_ms=4, known_ms=4, authorized=True, indexed=True)
    assert k.task_status("work", authorized=True)["steps"]["read"][0] == "pending"
    assert guard
    # A new, explicitly approved plan in the larger scope verifies an actual
    # local benign payload rather than replaying the stale original plan.
    payload = tmp_path / "record.txt"
    payload.write_text("new local record", encoding="utf-8")
    digest = hashlib.sha256(payload.read_bytes()).hexdigest()
    latest = Fact("sha", "private", "file", "sha256", "work", digest, "operator", 4, 4)
    k.observe_fact(latest, authorized=True)
    good = perspective("new-read", latest)
    bad = perspective("wrong-read", latest, value="wrong", score=9999)
    fresh = {"effective_ms": 4, "known_ms": 4, "authorized": True, "indexed": True}
    recommendation = k.recommend((good, bad), **fresh)
    assert recommendation["winner"] == "new-read" and recommendation["rejected"] == {"wrong-read": ("contradicted",)}
    k.plan("corrected", (Step("read"),), authorized=True)
    k.bind_step_evidence("corrected", "read", good.claims, authorized=True)
    k.dispatch_with_evidence("corrected", "read", **fresh)
    assert hashlib.sha256(payload.read_bytes()).hexdigest() == digest
    k.settle_step("corrected", "read", success=True, receipt="sha-" + digest, verified=True, authorized=True)
    assert k.task_status("corrected", authorized=True)["steps"]["read"][0] == "succeeded"
    assert k.budget.snapshot()["remaining_tokens"] == 1000


def test_indexed_guard_exact_same_transaction_blocks_other_writer(tmp_path, monkeypatch):
    path = tmp_path / "kernel"
    k = create(path)
    a = Fact("actual", "private", "file", "status", "work", "ready", "operator", 1, 1)
    k.observe_fact(a, authorized=True)
    k.plan("work", (Step("read"),), authorized=True)
    k.bind_step_evidence("work", "read", (Claim(a.slot, "ready", ("actual",)),), authorized=True)
    started, blocked = Event(), Event()

    def writer():
        started.set()
        try:
            with sqlite3.connect(path, timeout=0.05) as sql:
                sql.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError as e:
            if "locked" in str(e):
                blocked.set()

    original = WorldLedger._indexed_snapshot_rows

    def check(db, *args, **kwargs):
        t = Thread(target=writer)
        t.start()
        assert started.wait(1)
        t.join(2)
        assert not t.is_alive() and blocked.is_set()
        return original(db, *args, **kwargs)

    monkeypatch.setattr(WorldLedger, "_indexed_snapshot_rows", staticmethod(check))
    result = k.dispatch_with_evidence("work", "read", effective_ms=2, known_ms=2, authorized=True, indexed=True)
    assert result["step"].name == "read"
    assert k.task_status("work", authorized=True)["steps"]["read"][0] == "dispatched"
