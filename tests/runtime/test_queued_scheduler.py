from threading import Event, Thread
from time import sleep

import pytest

from agh_cgk.runtime.admission import Request
from agh_cgk.runtime.budget import BudgetLedger, BudgetUnavailable, LeaseConflict
from agh_cgk.runtime.capacity import Capacity, CapacityPool
from agh_cgk.runtime.execution import Receipt
from agh_cgk.runtime.modules import ModuleKey, ModuleRegistry, ModuleSpec
from agh_cgk.runtime.queued import QueuedJob, QueuedScheduler
from agh_cgk.runtime.routing import Route
from agh_cgk.runtime.scheduler import Candidate, Scheduler


def create(path):
    ledger = BudgetLedger(path, total=1000, foreground=200, slots=4)
    pool = CapacityPool(Capacity(local_slots=2, memory_bytes=100), Capacity(local_slots=1))
    registry = ModuleRegistry(pool)
    return ledger, pool, registry, QueuedScheduler(Scheduler(ledger, pool, registry))


def job(
    name,
    *,
    background=False,
    invoke=None,
    arrival=0,
    deadline=1000,
    priority=0,
    tokens=0,
    demand=None,
    modules=(),
    latency=1,
):
    demand = Capacity(local_slots=1) if demand is None else demand
    candidate = Candidate(
        Route("route", int(tokens > 0), tokens, latency, 9500, True, True),
        demand,
        modules,
        invoke or (lambda _: name),
        lambda _: Receipt(tokens, "receipt-" + name),
    )
    return QueuedJob(Request(name, demand, arrival, deadline, priority, background), (candidate,), 9000, 100)


def test_real_threads_preserve_foreground_and_release_once(tmp_path):
    ledger, pool, _registry, q = create(tmp_path / "ledger")
    started, release = Event(), Event()
    calls = []
    results = []

    def background(_):
        calls.append("bg-1")
        started.set()
        assert release.wait(5)
        return "bg-1"

    q.submit(job("bg-1", background=True, invoke=background))
    worker = Thread(target=lambda: results.append(q.run_next(now_ms=1)))
    worker.start()
    assert started.wait(2)
    q.submit(job("bg-2", background=True, priority=100))
    q.submit(job("fg", invoke=lambda _: calls.append("fg") or "fg"))
    r = q.run_next(now_ms=2)
    assert r["task"] == "fg" and r["result"].state == "settled"
    assert q.run_next(now_ms=3)["task"] is None
    assert q.status()["pending"] == ("bg-2",)
    release.set()
    worker.join(5)
    assert not worker.is_alive() and results[0]["result"].state == "settled"
    assert q.run_next(now_ms=4)["task"] == "bg-2"
    assert calls == ["bg-1", "fg"]
    assert q.status() == {"pending": (), "active": (), "completed_count": 3}
    assert pool.available() == pool.total and ledger.audit() == (0, 0, 0)
    for name in ("bg-1", "bg-2", "fg"):
        assert ledger.read_lease(name).state == "settled"


def test_expiry_cancel_and_pre_dispatch_deadline_never_meter(tmp_path):
    ledger, pool, registry, q = create(tmp_path / "ledger")

    def fail(_):
        pytest.fail("must not dispatch")

    q.submit(job("expired", deadline=1, invoke=fail))
    q.submit(job("canceled", invoke=fail))
    q.cancel_waiting("canceled")
    key = ModuleKey("slow", "1")
    registry.register(ModuleSpec(key, (), Capacity(memory_bytes=5), lambda _: sleep(0.045) or "ready", lambda _: None))
    q.submit(job("deadline", deadline=20, invoke=fail, modules=(key,)))
    result = q.run_next(now_ms=2)
    assert result["expired"] == ("expired",) and result["task"] == "deadline"
    assert result["result"].state == "deadline_before_dispatch"
    for name in ("expired", "canceled", "deadline"):
        with pytest.raises(LeaseConflict):
            ledger.read_lease(name)
    assert pool.available().local_slots == pool.total.local_slots


def test_unknown_remote_result_releases_queue_capacity_without_replay(tmp_path):
    ledger, pool, registry, q = create(tmp_path / "ledger")
    calls = []

    def fail(_):
        calls.append("call")
        raise BudgetUnavailable("unknown provider outcome")

    q.submit(job("unknown", tokens=10, invoke=fail))
    with pytest.raises(BudgetUnavailable):
        q.run_next(now_ms=1)
    assert ledger.read_lease("unknown").state == "unknown"
    assert pool.available() == pool.total
    with pytest.raises(LeaseConflict):
        q.submit(job("unknown", tokens=10, invoke=fail))
    # Restarting the in-memory queue does not erase the durable attempt.
    new = QueuedScheduler(Scheduler(ledger, pool, registry))
    new.submit(job("unknown", tokens=10, invoke=fail))
    with pytest.raises(LeaseConflict):
        new.run_next(now_ms=2)
    assert calls == ["call"] and pool.available() == pool.total
    assert ledger.audit() == (10, 0, 0)


def test_queued_reservation_must_cover_every_route(tmp_path):
    _, _, _, q = create(tmp_path / "ledger")
    j = job("op")
    from dataclasses import replace

    with pytest.raises(ValueError):
        QueuedJob(replace(j.request, demand=Capacity()), j.candidates, 9000, 100)
    with pytest.raises(ValueError):
        QueuedJob(replace(j.request, checkpoint_safe_local=True), j.candidates, 9000, 100)
    assert q.status()["pending"] == ()


def test_durable_foreground_slot_denial_requeues_only_before_dispatch(tmp_path):
    ledger = BudgetLedger(tmp_path / "ledger", total=100, foreground=20, slots=2)
    pool = CapacityPool(Capacity(local_slots=2), Capacity(local_slots=1))
    q = QueuedScheduler(Scheduler(ledger, pool, ModuleRegistry(pool)), retry_ms=5)
    # Other trusted host uses the durable ledger independently of this local queue.
    ledger.reserve("other-fg", 0)
    ledger.dispatch("other-fg")
    q.submit(job("bg", background=True))
    result = q.run_next(now_ms=1)
    assert result["deferred"] == "bg" and not ledger.has_lease("bg")
    assert q.status()["pending"] == ("bg",) and pool.available() == pool.total
    ledger.settle("other-fg", 0, receipt="other-receipt")
    assert q.run_next(now_ms=4)["task"] is None
    assert q.run_next(now_ms=6)["result"].state == "settled"
    assert pool.available() == pool.total


def test_provider_cannot_fake_pre_dispatch_signal(tmp_path):
    from agh_cgk.runtime.execution import PreDispatchUnavailable

    ledger, pool, _registry, q = create(tmp_path / "ledger")

    def fail(_):
        raise PreDispatchUnavailable("provider raised same exception class")

    q.submit(job("bad", tokens=5, invoke=fail))
    with pytest.raises(PreDispatchUnavailable):
        q.run_next(now_ms=1)
    assert ledger.read_lease("bad").state == "unknown"
    assert q.status()["pending"] == () and pool.available() == pool.total
