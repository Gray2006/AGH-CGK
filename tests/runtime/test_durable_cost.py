import pytest

from agh_cgk.runtime.budget import BudgetLedger
from agh_cgk.runtime.estimate import Cost, DurableCostHistory, Workload, choose_cost_informed
from agh_cgk.runtime.routing import Route


def test_actual_settled_receipts_persist_and_unknown_excluded(tmp_path):
    p = tmp_path / "ledger"
    b = BudgetLedger(p, total=1000, foreground=0, slots=2)
    history = DurableCostHistory(b, window=3, minimum_samples=2)
    key = Workload("model", "task", False, "v1")
    for i, actual in enumerate((10, 20, 30, 40)):
        op = f"op{i}"
        b.reserve(op, 100)
        b.dispatch(op)
        b.settle(op, actual, receipt=f"receipt{i}")
        assert history.record(key, op, actual * 2, verified=True)
        assert not history.record(key, op, actual * 2, verified=True)
    b.reserve("uncertain", 100)
    b.dispatch("uncertain")
    b.mark_unknown("uncertain")
    with pytest.raises(ValueError):
        history.record(key, "uncertain", 10, verified=True)
    b = BudgetLedger(p, total=1000, foreground=0, slots=2)
    history = DurableCostHistory(b, window=3, minimum_samples=2)
    assert history.estimate(key, floor=Cost(1, 1)) == (Cost(40, 80), 3)
    assert history.estimate(Workload("model", "task", True, "v1"), floor=Cost(5, 10)) == (Cost(5, 10), 0)


def test_estimate_selection_never_reduces_hard_cap():
    routes = [Route("a", 1, 100, 100, 9000, True, True), Route("b", 2, 200, 200, 9000, True, True)]
    estimates = {"a": Cost(75, 80), "b": Cost(20, 40)}
    selected = choose_cost_informed(routes, estimates, minimum_quality=8000, budget=200, deadline_ms=200)
    assert selected == routes[1] and selected.tokens == 200
    assert choose_cost_informed(routes, estimates, minimum_quality=8000, budget=100, deadline_ms=100) == routes[0]
    estimates["a"] = Cost(101, 10)
    assert choose_cost_informed(routes, estimates, minimum_quality=8000, budget=100, deadline_ms=100) is None


def test_scheduler_optin_expected_cost_path_reserves_original_cap(tmp_path):
    from agh_cgk.runtime.capacity import Capacity, CapacityPool
    from agh_cgk.runtime.execution import Receipt
    from agh_cgk.runtime.modules import ModuleRegistry
    from agh_cgk.runtime.scheduler import Candidate, Scheduler

    b = BudgetLedger(tmp_path / "epoch", total=1000, foreground=0, slots=2)
    p = CapacityPool(Capacity(local_slots=1))
    s = Scheduler(b, p, ModuleRegistry(p))

    def run(_):
        assert b.read_lease("run").reserved == 200
        return "ok"

    candidates = (
        Candidate(Route("a", 1, 100, 100, 9000, True, True), Capacity(), (), lambda _: pytest.fail(), lambda _: None),
        Candidate(Route("b", 2, 200, 200, 9000, True, True), Capacity(), (), run, lambda _: Receipt(20, "rcpt")),
    )
    selected = s.run(
        "run", candidates, quality=8000, budget=200, deadline_ms=200, estimates={"a": Cost(75, 80), "b": Cost(20, 40)}
    )
    assert selected.route == "b" and b.audit() == (20, 0, 0)
