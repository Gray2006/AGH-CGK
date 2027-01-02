import concurrent.futures
import os
import random
from pathlib import Path

import pytest

from agh_cgk.runtime import BudgetLedger, BudgetUnavailable, LeaseConflict, Route, choose_route
from agh_cgk.runtime.native import NativeRouter


def test_restart_uncertain_bill(tmp_path):
    path = tmp_path / "epoch.sqlite"
    a = BudgetLedger(path, total=1000, foreground=0, slots=2)
    a.reserve("A", 600)
    a.dispatch("A")
    del a
    b = BudgetLedger(path, total=1000, foreground=0, slots=2)
    b.recover_interrupted("A")
    assert b.snapshot()["occupied_slots"] == 0
    assert b.snapshot()["remaining_tokens"] == 400
    with pytest.raises(BudgetUnavailable):
        b.reserve("B", 500)
    with pytest.raises(LeaseConflict):
        b.dispatch("A")
    b.settle("A", 420, receipt="verified-a")
    b.settle("A", 420, receipt="verified-a")
    assert b.snapshot()["remaining_tokens"] == 580
    b.reserve("B", 500)
    b.cancel("B")
    assert b.snapshot()["remaining_tokens"] == 580


def test_foreground_capacity(tmp_path):
    b = BudgetLedger(tmp_path / "ledger", total=1000, foreground=400, slots=2)
    with pytest.raises(BudgetUnavailable):
        b.reserve("too much", 601, pool="background")
    b.reserve("worker", 600, pool="background")
    with pytest.raises(BudgetUnavailable):
        b.reserve("another", 0, pool="background")
    b.reserve("ui", 400)
    assert b.snapshot()["remaining_tokens"] == 0
    assert b.snapshot()["occupied_slots"] == 2


def test_provider_overrun_persists_and_stops(tmp_path):
    path = tmp_path / "ledger"
    b = BudgetLedger(path, total=100, foreground=0, slots=3)
    b.reserve("a", 40)
    b.reserve("b", 40)
    b.dispatch("a")
    b.settle("a", 61, receipt="r")
    b = BudgetLedger(path, total=100, foreground=0, slots=3)
    assert b.snapshot()["accounted_tokens"] == 101
    assert b.snapshot()["breached"]
    with pytest.raises(BudgetUnavailable):
        b.dispatch("b")
    b.cancel("b")
    with pytest.raises(BudgetUnavailable):
        b.reserve("new", 1)


def test_atomic_concurrency(tmp_path):
    b = BudgetLedger(tmp_path / "ledger", total=100, foreground=0, slots=10)

    def request(i):
        try:
            b.reserve(str(i), 30)
            return True
        except BudgetUnavailable:
            return False

    with concurrent.futures.ThreadPoolExecutor(max_workers=15) as ex:
        assert sum(ex.map(request, range(20))) == 3
    assert b.snapshot()["accounted_tokens"] == 90


def test_idempotency_and_separate_epochs(tmp_path):
    b = BudgetLedger(tmp_path / "epoch", total=100, foreground=0, slots=2)
    a = b.reserve("a", 10)
    assert b.reserve("a", 10) == a
    with pytest.raises(LeaseConflict):
        b.reserve("a", 11)
    with pytest.raises(LeaseConflict):
        b.settle("a", 2, receipt="receipt")
    b.dispatch("a")
    with pytest.raises(LeaseConflict):
        b.cancel("a")
    b.settle("a", 2, receipt="receipt")
    b.reserve("b", 10)
    b.dispatch("b")
    with pytest.raises(LeaseConflict):
        b.settle("b", 2, receipt="receipt")
    with pytest.raises(LeaseConflict):
        BudgetLedger(tmp_path / "epoch", total=101, foreground=0, slots=2)
    assert BudgetLedger(tmp_path / "other", total=100, foreground=0, slots=2).snapshot()["remaining_tokens"] == 100


@pytest.mark.parametrize("bad", [-1, True, 1.5, 2**63])
def test_invalid_quantity(tmp_path, bad):
    b = BudgetLedger(tmp_path / "epoch", total=100, foreground=0, slots=2)
    with pytest.raises(ValueError):
        b.reserve("bad", bad)


def test_route_quality_evidence_authority():
    rows = [
        Route("local", 0, 0, 1, 9000, False, True),
        Route("blocked", 1, 1, 1, 9999, True, False),
        Route("weak", 1, 1, 1, 5000, True, True),
        Route("valid", 2, 30, 100, 9000, True, True),
    ]
    assert choose_route(rows, minimum_quality=8000, budget=30, deadline_ms=100).name == "valid"
    assert choose_route(rows, minimum_quality=8000, budget=29, deadline_ms=100) is None


def test_native_fallback():
    rows = [Route("local", 0, 0, 1, 9500, True, True)]
    assert (
        NativeRouter(Path("/nonexistent/native.so")).choose(rows, minimum_quality=8000, budget=0, deadline_ms=1)
        == rows[0]
    )


def test_native_differential():
    library = os.environ.get("CGK_SCHEDULER_NATIVE")
    if not library:
        pytest.skip("optional native library not built")
    native = NativeRouter(Path(library))
    assert native.available
    rnd = random.Random(912)
    for i in range(400):
        rows = []
        for j in range(rnd.randrange(0, 100)):
            tier = rnd.randrange(4)
            rows.append(
                Route(
                    f"route-{j:03}",
                    tier,
                    0 if tier == 0 else rnd.randrange(100),
                    rnd.randrange(200),
                    rnd.randrange(10001),
                    rnd.choice([True, False]),
                    rnd.choice([True, False]),
                )
            )
        limits = {
            "minimum_quality": rnd.randrange(10001),
            "budget": rnd.randrange(100),
            "deadline_ms": rnd.randrange(200),
        }
        assert native.choose(rows, **limits) == choose_route(rows, **limits), i


def test_host_entry_no_replay(tmp_path):
    from agh_cgk.runtime.execution import MeteredRuntime, Receipt

    ledger = BudgetLedger(tmp_path / "epoch", total=100, foreground=0, slots=2)
    runtime = MeteredRuntime(ledger)
    calls = []

    def fake_provider():
        calls.append(1)
        return "provider output"

    assert runtime.run("op", 40, fake_provider, lambda _: Receipt(20, "authenticated-id")) == "provider output"
    with pytest.raises(LeaseConflict):
        runtime.run("op", 40, fake_provider, lambda _: Receipt(20, "authenticated-id"))
    assert calls == [1]
    assert ledger.snapshot()["remaining_tokens"] == 80
    runtime.run("unknown", 40, fake_provider, lambda _: None)
    assert ledger.snapshot()["remaining_tokens"] == 40
    assert ledger.snapshot()["occupied_slots"] == 0


def test_host_timeout_preserves_bill(tmp_path):
    from agh_cgk.runtime.execution import MeteredRuntime

    ledger = BudgetLedger(tmp_path / "epoch", total=100, foreground=0, slots=2)
    runtime = MeteredRuntime(ledger)

    def fail():
        raise TimeoutError("provider timeout")

    with pytest.raises(TimeoutError):
        runtime.run("op", 80, fail, lambda _: None)
    assert ledger.snapshot()["remaining_tokens"] == 20
    assert ledger.snapshot()["unreconciled"] == ("op",)


def test_verified_artifact_cache():
    from dataclasses import replace

    from agh_cgk.runtime.artifacts import ArtifactCache, ArtifactKey, VerifiedArtifact

    cache = ArtifactCache(10, 2)
    key = ArtifactKey("alice", "chat", "summary", "v1", "perm1", "evidence1")
    value = VerifiedArtifact(b"12345", "receipt", 10)
    assert cache.put_verified(key, value, now_ms=0)
    assert cache.get(key, now_ms=9) == value
    for field in ("principal", "scope", "module_version", "permission_revision", "evidence_revision"):
        assert cache.get(replace(key, **{field: "changed"}), now_ms=9) is None
    assert cache.get(key, now_ms=10) is None
    assert cache.put_verified(key, value, now_ms=1)
    assert cache.invalidate_scope("alice", "chat") == 1
    assert cache.get(key, now_ms=2) is None
    assert not cache.put_verified(key, VerifiedArtifact(b"x" * 11, "r", 10), now_ms=1)
    assert cache.put_verified(key, value, now_ms=1)
    assert cache.put_verified(replace(key, artifact="second"), value, now_ms=1)
    assert cache.put_verified(replace(key, artifact="third"), value, now_ms=1)
    assert cache.get(key, now_ms=2) is None


def test_real_cgk_context_host_entry(tmp_path):
    from agh_cgk.adapters.llm import MockLLM
    from agh_cgk.loop import CGKContext
    from agh_cgk.runtime.execution import MeteredRuntime

    ledger = BudgetLedger(tmp_path / "epoch", total=3000, foreground=0, slots=2)
    ctx = CGKContext(llm=MockLLM())
    runtime = MeteredRuntime(ledger)
    result = runtime.run(
        "local-fixture", 1000, lambda: ctx.call_llm("你好", idempotency_key="local-fixture"), lambda _: None
    )
    assert "text" in result
    assert ledger.snapshot()["remaining_tokens"] == 2000
    assert ledger.snapshot()["unreconciled"] == ("local-fixture",)


def test_cost_estimates_separate_workloads_and_floor():
    from agh_cgk.runtime.estimate import Cost, CostHistory, Workload

    model = Workload("model", "dialogue", False, "v1")
    cold = Workload("model", "dialogue", True, "v1")
    history = CostHistory(window=20, minimum_samples=20)
    for i in range(20):
        assert history.record_verified(model, str(i), Cost(i + 1, 2 * i))
    assert not history.record_verified(model, "19", Cost(20, 38))
    with pytest.raises(ValueError):
        history.record_verified(cold, "19", Cost(20, 38))
    assert history.estimate(model, floor=Cost(10, 50)) == (Cost(19, 50), 20)
    assert history.estimate(cold, floor=Cost(10, 50)) == (Cost(10, 50), 0)
