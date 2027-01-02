import concurrent.futures
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

from agh_cgk.runtime.budget import BudgetLedger, BudgetUnavailable, LeaseConflict
from agh_cgk.runtime.capacity import Capacity, CapacityPool
from agh_cgk.runtime.modules import ModuleKey, ModuleRegistry, ModuleSpec


def test_local_resources_atomic_and_foreground():
    pool = CapacityPool(Capacity(8, 100, 4, 40, 4), Capacity(2, 20, 1, 10, 1))
    pool.acquire("bg", Capacity(6, 80, 3, 30, 3), background=True)
    with pytest.raises(BudgetUnavailable):
        pool.acquire("extra", Capacity(memory_bytes=1), background=True)
    assert pool.available() == Capacity(2, 20, 1, 10, 1)
    with pytest.raises(BudgetUnavailable):
        pool.acquire("invalid", Capacity(1, 21, 1, 1, 1))
    assert pool.available() == Capacity(2, 20, 1, 10, 1)
    with pool.hold("interactive", Capacity(2, 20, 1, 10, 1)):
        assert pool.available() == Capacity()
    pool.release("bg")
    assert pool.available() == Capacity(8, 100, 4, 40, 4)
    with pytest.raises(LeaseConflict):
        pool.release("bg")


def test_simultaneous_capacity():
    pool = CapacityPool(Capacity(4, 20))

    def attempt(i):
        try:
            pool.acquire(str(i), Capacity(1, 8))
            return 1
        except BudgetUnavailable:
            return 0

    with concurrent.futures.ThreadPoolExecutor(max_workers=10) as exe:
        assert sum(exe.map(attempt, range(20))) == 2
    assert pool.available() == Capacity(2, 4)


def test_lazy_modules_and_dependency_reference_counts():
    pool = CapacityPool(Capacity(memory_bytes=100))
    reg = ModuleRegistry(pool)
    events = []
    mem = ModuleKey("memory", "1")
    router = ModuleKey("router", "1")
    reg.register(
        ModuleSpec(
            mem,
            (),
            Capacity(memory_bytes=30),
            lambda deps: events.append("load memory") or object(),
            lambda _: events.append("close memory"),
        )
    )

    def load_router(deps):
        events.append("load router")
        assert mem in deps
        with pytest.raises(TypeError):
            deps[mem] = "bad"
        return object()

    reg.register(
        ModuleSpec(router, (mem,), Capacity(memory_bytes=40), load_router, lambda _: events.append("close router"))
    )
    assert not events
    with reg.use(router) as r:
        assert pool.available().memory_bytes == 30
        assert not reg.evict(mem)
        assert not reg.evict(router)
        with reg.use(router) as same:
            assert same is r
    assert events == ["load memory", "load router"]
    assert reg.evict_idle() == (router, mem)
    assert events == ["load memory", "load router", "close router", "close memory"]
    assert pool.available().memory_bytes == 100


def test_module_cycle_and_missing():
    pool = CapacityPool(Capacity(memory_bytes=100))
    reg = ModuleRegistry(pool)
    a, b = ModuleKey("a", "1"), ModuleKey("b", "1")
    reg.register(ModuleSpec(a, (b,), Capacity(memory_bytes=10), lambda _: object(), lambda _: None))
    with pytest.raises(LeaseConflict, match="unknown"), reg.use(a):
        pytest.fail("missing module")
    reg.register(ModuleSpec(b, (a,), Capacity(memory_bytes=10), lambda _: object(), lambda _: None))
    with pytest.raises(LeaseConflict, match="cycle"), reg.use(a):
        pytest.fail("cycle")
    assert pool.available().memory_bytes == 100
    assert not reg.status()


def test_failed_factory_and_disposal_fence():
    pool = CapacityPool(Capacity(memory_bytes=100))
    reg = ModuleRegistry(pool)
    a, b = ModuleKey("a", "1"), ModuleKey("b", "1")

    def fail(_):
        raise RuntimeError("failed")

    reg.register(ModuleSpec(a, (), Capacity(memory_bytes=20), lambda _: object(), fail))
    reg.register(ModuleSpec(b, (a,), Capacity(memory_bytes=30), fail, lambda _: None))
    with pytest.raises(RuntimeError), reg.use(b):
        pytest.fail("factory failed")
    assert pool.available().memory_bytes == 80
    assert reg.status() == ((a, 0, False),)
    with pytest.raises(RuntimeError):
        reg.evict(a)
    assert reg.status() == ((a, 0, True),)
    with pytest.raises(LeaseConflict, match="quarantined"), reg.use(a):
        pytest.fail("quarantined")
    assert pool.available().memory_bytes == 80


def test_aggregate_migration_and_tamper(tmp_path):
    p = tmp_path / "epoch"
    old = BudgetLedger(p, total=1000, foreground=100, slots=5)
    old.reserve("one", 300, pool="background")
    old.dispatch("one")
    old.mark_unknown("one")
    old.reserve("two", 200)
    with sqlite3.connect(p) as db:
        db.execute("DROP TABLE scheduler_totals")
    new = BudgetLedger(p, total=1000, foreground=100, slots=5)
    assert new.audit() == (500, 300, 1)
    new.settle("one", 120, receipt="r1")
    new.cancel("two")
    assert new.audit() == (120, 120, 0)
    with sqlite3.connect(p) as db:
        db.execute("UPDATE scheduler_totals SET accounted='121'")
    with pytest.raises(LeaseConflict, match="reconcile"):
        new.audit()
    with pytest.raises(LeaseConflict, match="mismatch"):
        BudgetLedger(p, total=1000, foreground=100, slots=5)


def test_actual_process_crash_reconciliation(tmp_path):
    p = tmp_path / "epoch"
    ledger = BudgetLedger(p, total=1000, foreground=100, slots=5)
    env = dict(os.environ)
    import agh_cgk

    package_root = Path(agh_cgk.__file__).resolve().parents[1]
    env["PYTHONPATH"] = str(package_root)
    code = """
import os,sys
from pathlib import Path
import agh_cgk
from agh_cgk.runtime.budget import BudgetLedger
assert Path(agh_cgk.__file__).resolve().parents[1] == Path(sys.argv[2]).resolve()
b=BudgetLedger(Path(sys.argv[1]),total=1000,foreground=100,slots=5)
b.reserve("remote",600)
b.dispatch("remote")
os._exit(23)
"""
    result = subprocess.run([sys.executable, "-c", code, str(p), str(package_root)], env=env, check=False)
    assert result.returncode == 23
    ledger = BudgetLedger(p, total=1000, foreground=100, slots=5)
    assert ledger.audit() == (600, 0, 1)
    ledger.recover_interrupted("remote")
    assert ledger.audit() == (600, 0, 0)
    with pytest.raises(BudgetUnavailable):
        ledger.reserve("next", 500)
    ledger.settle("remote", 420, receipt="provider")
    assert ledger.audit() == (420, 0, 0)


def test_counter_transaction_rollback(tmp_path, monkeypatch):
    p = tmp_path / "epoch"
    b = BudgetLedger(p, total=100, foreground=0, slots=5)

    def fail(*args, **kwargs):
        raise OSError("injected write failure")

    with monkeypatch.context() as m:
        m.setattr(BudgetLedger, "_adjust", fail)
        with pytest.raises(OSError):
            b.reserve("x", 20)
    assert b.audit() == (0, 0, 0)
    assert b.reserve("x", 20).state == "reserved"
    assert b.audit() == (20, 0, 1)


def test_joint_host_route_admission_and_single_call(tmp_path):
    from agh_cgk.runtime.execution import Receipt
    from agh_cgk.runtime.routing import Route
    from agh_cgk.runtime.scheduler import Candidate, Scheduler

    ledger = BudgetLedger(tmp_path / "epoch", total=1000, foreground=0, slots=3)
    pool = CapacityPool(Capacity(memory_bytes=100, local_slots=3))
    reg = ModuleRegistry(pool)
    module = ModuleKey("memory", "v1")
    reg.register(ModuleSpec(module, (), Capacity(memory_bytes=30), lambda _: "known", lambda _: None))
    sch = Scheduler(ledger, pool, reg)
    calls = []

    def invoke(deps):
        calls.append(deps[module])
        return "reply"

    route = Route("answer", 1, 100, 10, 9500, True, True)
    selected = Candidate(
        route, Capacity(memory_bytes=40, local_slots=1), (module,), invoke, lambda _: Receipt(80, "verified-1")
    )
    weak = Candidate(
        Route("bad", 0, 0, 1, 9999, False, True), Capacity(), (), lambda _: pytest.fail("unverified"), lambda _: None
    )
    assert sch.run("op", [weak, selected], quality=9800, budget=1000, deadline_ms=100).state == "no_eligible_route"
    assert not calls
    result = sch.run("op", [weak, selected], quality=9000, budget=1000, deadline_ms=100)
    assert result.route == "answer" and result.result == "reply"
    assert calls == ["known"]
    assert ledger.audit() == (80, 0, 0)
    assert pool.available() == Capacity(memory_bytes=70, local_slots=3)
    with pytest.raises(LeaseConflict):
        sch.run("op", [weak, selected], quality=9000, budget=1000, deadline_ms=100)
    assert calls == ["known"]
    assert reg.evict_idle() == (module,)


def test_joint_capacity_denial_does_not_dispatch(tmp_path):
    from agh_cgk.runtime.routing import Route
    from agh_cgk.runtime.scheduler import Candidate, Scheduler

    b = BudgetLedger(tmp_path / "epoch", total=1000, foreground=0, slots=3)
    pool = CapacityPool(Capacity(memory_bytes=10))
    r = ModuleRegistry(pool)
    selected = Candidate(
        Route("r", 1, 100, 10, 9000, True, True),
        Capacity(memory_bytes=11),
        (),
        lambda _: pytest.fail("not admitted"),
        lambda _: None,
    )
    with pytest.raises(BudgetUnavailable):
        Scheduler(b, pool, r).run("local", [selected], quality=8000, budget=1000, deadline_ms=100)
    assert b.audit() == (0, 0, 0)
    assert pool.available().memory_bytes == 10


def test_joint_unknown_receipt_visible(tmp_path):
    from agh_cgk.runtime.routing import Route
    from agh_cgk.runtime.scheduler import Candidate, Scheduler

    b = BudgetLedger(tmp_path / "epoch", total=1000, foreground=0, slots=3)
    pool = CapacityPool(Capacity(local_slots=1))
    r = ModuleRegistry(pool)
    selected = Candidate(
        Route("r", 1, 100, 10, 9000, True, True),
        Capacity(local_slots=1),
        (),
        lambda _: "observed output",
        lambda _: None,
    )
    result = Scheduler(b, pool, r).run("remote", [selected], quality=8000, budget=1000, deadline_ms=100)
    assert result.state == "unknown"
    assert b.audit() == (100, 0, 0)
    assert pool.available().local_slots == 1
