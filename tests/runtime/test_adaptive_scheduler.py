import sqlite3

import pytest

from agh_cgk.runtime.adaptive import AdaptiveScheduler
from agh_cgk.runtime.budget import BudgetLedger, LeaseConflict
from agh_cgk.runtime.capacity import Capacity, CapacityPool
from agh_cgk.runtime.estimate import Cost, DurableCostHistory, Workload
from agh_cgk.runtime.execution import Receipt
from agh_cgk.runtime.modules import ModuleRegistry
from agh_cgk.runtime.routing import Route
from agh_cgk.runtime.scheduler import Candidate, Scheduler


def build(tmp_path, *, total=10000):
    ledger = BudgetLedger(tmp_path / "budget", total=total, foreground=0, slots=4)
    pool = CapacityPool(Capacity(memory_bytes=100, local_slots=2))
    sch = Scheduler(ledger, pool, ModuleRegistry(pool))
    history = DurableCostHistory(ledger, minimum_samples=3, window=10)
    return ledger, sch, history, AdaptiveScheduler(sch, history)


def seed(ledger, history, workload, label, bound, actual):
    for i in range(3):
        op = f"{label}-{i}"
        ledger.reserve(op, bound)
        ledger.dispatch(op)
        ledger.settle(op, actual, receipt=f"{label}-receipt-{i}")
        history.record(workload, op, 1, verified=True)


def test_measured_ranking_preserves_hard_cap_and_cold_partition(tmp_path):
    b, _sch, h, adaptive = build(tmp_path)
    a, z = Workload("model-a", "reply", False, "v1"), Workload("model-z", "reply", False, "v1")
    seed(b, h, a, "train-a", 100, 90)
    seed(b, h, z, "train-z", 120, 20)
    calls = []
    x = Candidate(
        Route("a", 1, 100, 100, 9500, True, True),
        Capacity(),
        (),
        lambda _: calls.append("a") or "a",
        lambda _: Receipt(80, f"actual-{len(calls)}"),
    )
    y = Candidate(
        Route("z", 1, 120, 100, 9500, True, True),
        Capacity(),
        (),
        lambda _: calls.append("z") or "z",
        lambda _: Receipt(25, f"actual-{len(calls)}"),
    )
    floors = {"a": Cost(0, 0), "z": Cost(0, 0)}
    warm = adaptive.run(
        "warm", (x, y), {"a": a, "z": z}, floors, quality=9000, budget=120, deadline_ms=1000, authorized_learning=True
    )
    assert warm.result.route == "z" and warm.observation == "recorded"
    assert warm.predictions[1].expected.tokens == 20
    assert b.read_lease("warm").reserved == 120
    budget = adaptive.run("cap", (x, y), {"a": a, "z": z}, floors, quality=9000, budget=100, deadline_ms=1000)
    assert budget.result.route == "a" and b.read_lease("cap").reserved == 100
    cold = adaptive.run(
        "cold",
        (x, y),
        {"a": a, "z": Workload("model-z", "reply", True, "v1")},
        floors,
        quality=9000,
        budget=120,
        deadline_ms=1000,
    )
    assert (
        cold.result.route == "a" and not cold.predictions[1].from_history and cold.predictions[1].expected.tokens == 120
    )
    assert calls == ["z", "a", "a"]


def test_unknown_and_record_error_never_replays(tmp_path, monkeypatch):
    b, _, h, adaptive = build(tmp_path)
    key = Workload("m", "family", False, "v1")
    calls = []
    unknown = Candidate(
        Route("u", 1, 50, 100, 10000, True, True),
        Capacity(),
        (),
        lambda _: calls.append("unknown") or "reply",
        lambda _: None,
    )
    result = adaptive.run(
        "u",
        (unknown,),
        {"u": key},
        {"u": Cost(0, 0)},
        quality=9000,
        budget=100,
        deadline_ms=1000,
        authorized_learning=True,
    )
    assert result.result.state == "unknown" and result.observation == "unsettled"
    assert h.estimate(key, floor=Cost(0, 0))[1] == 0
    confirmed = Candidate(
        Route("c", 1, 50, 100, 10000, True, True),
        Capacity(),
        (),
        lambda _: calls.append("confirmed") or "reply",
        lambda _: Receipt(10, "receipt"),
    )

    def fail(*args, **kwargs):
        raise sqlite3.OperationalError("disk failure")

    monkeypatch.setattr(h, "record", fail)
    result = adaptive.run(
        "c",
        (confirmed,),
        {"c": key},
        {"c": Cost(0, 0)},
        quality=9000,
        budget=100,
        deadline_ms=1000,
        authorized_learning=True,
    )
    assert result.result.state == "settled" and result.observation == "record-unavailable"
    assert b.read_lease("c").actual == 10
    assert calls == ["unknown", "confirmed"]


def test_tampered_cost_receipts_rejected_before_route(tmp_path):
    b, _, h, adaptive = build(tmp_path)
    key = Workload("m", "family", False, "v1")
    seed(b, h, key, "train", 50, 20)
    with sqlite3.connect(b.path) as db:
        db.execute("UPDATE runtime_cost_receipts SET tokens=1 WHERE seq=1")
    cand = Candidate(
        Route("r", 1, 50, 100, 10000, True, True),
        Capacity(),
        (),
        lambda _: pytest.fail("corrupt history"),
        lambda _: None,
    )
    with pytest.raises(LeaseConflict, match="settled ledger"):
        adaptive.run("job", (cand,), {"r": key}, {"r": Cost(0, 0)}, quality=9000, budget=100, deadline_ms=1000)
    with pytest.raises(LeaseConflict):
        b.read_lease("job")


def test_mixed_preparation_not_a_normal_cost_sample(tmp_path):
    _b, _, h, adaptive = build(tmp_path)
    blocked = Candidate(
        Route("bad", 0, 0, 1, 10000, True, True),
        Capacity(memory_bytes=101),
        (),
        lambda _: pytest.fail("denied"),
        lambda _: None,
    )
    good = Candidate(
        Route("good", 1, 50, 100, 10000, True, True),
        Capacity(),
        (),
        lambda _: "result",
        lambda _: Receipt(15, "verified"),
    )
    keys = {"bad": Workload("m", "bad", False, "v1"), "good": Workload("m", "good", False, "v1")}
    r = adaptive.run(
        "op",
        (blocked, good),
        keys,
        {"bad": Cost(0, 0), "good": Cost(0, 0)},
        quality=9000,
        budget=100,
        deadline_ms=1000,
        allow_capacity_fallback=True,
        authorized_learning=True,
    )
    assert r.result.preparation_failures == ("bad",)
    assert r.result.route == "good" and r.observation == "mixed-preparation"
    assert h.estimate(keys["good"], floor=Cost(0, 0))[1] == 0
