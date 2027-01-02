import pytest

from agh_cgk.runtime.budget import BudgetLedger, BudgetUnavailable, LeaseConflict
from agh_cgk.runtime.capacity import Capacity, CapacityPool
from agh_cgk.runtime.estimate import Cost
from agh_cgk.runtime.execution import Receipt
from agh_cgk.runtime.modules import ModuleKey, ModuleRegistry, ModuleSpec
from agh_cgk.runtime.routing import Route
from agh_cgk.runtime.scheduler import Candidate, Scheduler


def test_fallback_releases_only_new_bundle_and_never_relaxes_quality(tmp_path):
    b = BudgetLedger(tmp_path / "epoch", total=1000, foreground=200, slots=4)
    pool = CapacityPool(Capacity(memory_bytes=100, local_slots=4), Capacity(memory_bytes=20, local_slots=1))
    reg = ModuleRegistry(pool)
    old, dep, large = [ModuleKey(n, "1") for n in ("old", "dep", "large")]
    events = []
    for key, demand, deps in (
        (old, 20, ()),
        (dep, 20, ()),
        (large, 70, (dep,)),
    ):
        reg.register(
            ModuleSpec(
                key,
                deps,
                Capacity(memory_bytes=demand),
                lambda _, k=key: events.append(("load", k)) or k,
                lambda v: events.append(("close", v)),
            )
        )
    with reg.use(old):
        pass
    calls = []
    bad = Candidate(
        Route("cheap", 0, 0, 10, 9900, True, True),
        Capacity(memory_bytes=1),
        (dep, large),
        lambda _: pytest.fail("inadmissible local call"),
        lambda _: None,
    )
    forbidden = Candidate(
        Route("forbidden", 0, 0, 1, 10000, True, False),
        Capacity(),
        (),
        lambda _: pytest.fail("unauthorized"),
        lambda _: None,
    )
    weak = Candidate(
        Route("weak", 0, 0, 1, 4000, True, True), Capacity(), (), lambda _: pytest.fail("quality floor"), lambda _: None
    )
    good = Candidate(
        Route("good", 1, 100, 20, 9500, True, True),
        Capacity(memory_bytes=30, local_slots=1),
        (old,),
        lambda d: calls.append(d[old]) or "answer",
        lambda _: Receipt(80, "actual"),
    )
    result = Scheduler(b, pool, reg).run(
        "job",
        (bad, weak, good, forbidden),
        quality=9000,
        budget=100,
        deadline_ms=1000,
        background=True,
        allow_capacity_fallback=True,
        estimates={"cheap": Cost(0, 10), "weak": Cost(0, 1), "good": Cost(90, 20), "forbidden": Cost(0, 1)},
    )
    assert result.route == "good" and result.state == "settled" and result.result == "answer"
    assert calls == [old]
    assert events == [("load", old), ("load", dep), ("close", dep)]
    assert reg.status() == ((old, 0, False),)
    assert b.audit() == (80, 80, 0)
    assert pool.available().memory_bytes == 80


def test_no_fallback_after_actual_dispatch_exception(tmp_path):
    b = BudgetLedger(tmp_path / "epoch", total=1000, foreground=0, slots=2)
    pool = CapacityPool(Capacity(memory_bytes=20))
    reg = ModuleRegistry(pool)
    calls = []

    def provider_failure(_):
        calls.append("dispatched")
        raise BudgetUnavailable("provider failed after dispatch")

    first = Candidate(Route("first", 1, 20, 5, 9500, True, True), Capacity(), (), provider_failure, lambda _: None)
    alternative = Candidate(
        Route("second", 1, 30, 5, 9500, True, True),
        Capacity(),
        (),
        lambda _: pytest.fail("must not resubmit"),
        lambda _: None,
    )
    with pytest.raises(BudgetUnavailable):
        Scheduler(b, pool, reg).run(
            "job",
            (first, alternative),
            quality=9000,
            budget=100,
            deadline_ms=1000,
            allow_capacity_fallback=True,
        )
    assert calls == ["dispatched"]
    assert b.read_lease("job").state == "unknown"
    assert b.audit() == (20, 0, 0)


def test_all_capacity_denied_and_malformed_constraints(tmp_path):
    b = BudgetLedger(tmp_path / "epoch", total=100, foreground=0, slots=2)
    pool = CapacityPool(Capacity(memory_bytes=10))
    r = ModuleRegistry(pool)
    sch = Scheduler(b, pool, r)
    bad = Candidate(
        Route("bad", 0, 0, 10, 10000, True, True),
        Capacity(memory_bytes=11),
        (),
        lambda _: pytest.fail("should not invoke"),
        lambda _: None,
    )
    result = sch.run("job", (bad,), quality=9000, budget=100, deadline_ms=1000, allow_capacity_fallback=True)
    assert result.state == "capacity_unavailable"
    with pytest.raises(LeaseConflict):
        b.read_lease("job")
    with pytest.raises(ValueError):
        sch.run("job", (bad,), quality=9000, budget=100, deadline_ms=-1, allow_capacity_fallback=True)


def test_failed_bundle_disposal_quarantines_no_fallback(tmp_path):
    b = BudgetLedger(tmp_path / "epoch", total=100, foreground=0, slots=2)
    pool = CapacityPool(Capacity(memory_bytes=10))
    r = ModuleRegistry(pool)
    dep, root = ModuleKey("dep", "1"), ModuleKey("root", "1")

    def dispose(_):
        raise BudgetUnavailable("uncertain disposal")

    r.register(ModuleSpec(dep, (), Capacity(memory_bytes=5), lambda _: object(), dispose))
    r.register(ModuleSpec(root, (dep,), Capacity(memory_bytes=8), lambda _: object(), lambda _: None))
    bad = Candidate(
        Route("bad", 0, 0, 1, 10000, True, True),
        Capacity(),
        (root,),
        lambda _: pytest.fail("not admitted"),
        lambda _: None,
    )
    good = Candidate(
        Route("good", 1, 10, 1, 10000, True, True),
        Capacity(),
        (),
        lambda _: pytest.fail("must reconcile"),
        lambda _: None,
    )
    with pytest.raises(LeaseConflict, match="disposal"):
        Scheduler(b, pool, r).run(
            "job", (bad, good), quality=9000, budget=100, deadline_ms=1000, allow_capacity_fallback=True
        )
    assert r.status() == ((dep, 0, True),)
    assert pool.available().memory_bytes == 5
    assert b.audit() == (0, 0, 0)


def test_failed_preparation_consumes_estimated_deadline(tmp_path, monkeypatch):
    import agh_cgk.runtime.scheduler as scheduler

    times = iter((0, 11_000_000))
    monkeypatch.setattr(scheduler, "monotonic_ns", lambda: next(times))
    b = BudgetLedger(tmp_path / "epoch", total=100, foreground=0, slots=2)
    pool = CapacityPool(Capacity(memory_bytes=1))
    reg = ModuleRegistry(pool)
    blocked = Candidate(
        Route("blocked", 0, 0, 0, 10000, True, True),
        Capacity(memory_bytes=2),
        (),
        lambda _: pytest.fail("capacity"),
        lambda _: None,
    )
    instant = Candidate(
        Route("instant", 1, 1, 0, 10000, True, True),
        Capacity(),
        (),
        lambda _: pytest.fail("deadline expired"),
        lambda _: None,
    )
    result = Scheduler(b, pool, reg).run(
        "job", (blocked, instant), quality=9000, budget=10, deadline_ms=10, allow_capacity_fallback=True
    )
    assert result.state == "capacity_unavailable"
    assert b.audit() == (0, 0, 0)
