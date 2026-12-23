"""Unit tests: purpose tags, caps, TTL reclaim, over-reserved violation, no auto top-up."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector

from agh_cgk.ledger_adapter import LedgerAdapter, PurposeCapExceeded


def test_purpose_is_encoded_in_owner(adapter: LedgerAdapter):
    res = adapter.reserve(
        purpose="exploration",
        principal="cgk/agent",
        operation="search",
        estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
        max_tokens=10,
        idempotency_key="k-1",
    )
    assert res.lease.owner == "purpose:exploration:cgk/agent:search"


def test_negative_max_tokens_is_rejected(adapter: LedgerAdapter):
    with pytest.raises(ValueError):
        adapter.reserve(
            purpose="execution",
            principal="a",
            operation="x",
            estimate=BudgetVector(compute_units=1, wall_ms=1, usd=0.0),
            max_tokens=0,
            idempotency_key="k",
        )


def test_caps_must_not_exceed_one():
    from agh.ledger import Ledger

    with pytest.raises(ValueError):
        LedgerAdapter(
            Ledger(BudgetVector(compute_units=10, wall_ms=100, usd=1.0)), caps={"exploration": 0.6, "execution": 0.6}
        )


def test_purpose_cap_blocks_and_never_auto_tops_up():
    from agh.ledger import Ledger

    ledger = Ledger(BudgetVector(compute_units=100, wall_ms=1000, usd=1.0))
    notifications = []
    clock = __import__("agh_cgk.events.clock", fromlist=["FakeClock"]).FakeClock()
    ledger = Ledger(BudgetVector(compute_units=100, wall_ms=1000, usd=1.0), clock=clock.now_ms)
    adapter = LedgerAdapter(ledger, clock=clock, on_budget_exceeded=notifications.append)
    # exploration cap = 15% of 100 = 15 compute units
    adapter.reserve(
        purpose="exploration",
        principal="a",
        operation="search",
        estimate=BudgetVector(compute_units=10, wall_ms=10, usd=0.1),
        max_tokens=10,
        idempotency_key="k-1",
    )
    with pytest.raises(PurposeCapExceeded):
        adapter.reserve(
            purpose="exploration",
            principal="a",
            operation="search",
            estimate=BudgetVector(compute_units=10, wall_ms=10, usd=0.1),
            max_tokens=10,
            idempotency_key="k-2",
        )
    assert adapter.cap_share("exploration") == 0.15
    assert ledger.budget.compute_units == 100.0
    assert notifications and notifications[-1]["violation"] == "cap"
    assert notifications[-1]["action"] == "human_requested"


def test_over_reserved_settlement_records_violation_and_notifies(adapter: LedgerAdapter):
    notifications = []
    adapter.on_budget_exceeded = notifications.append
    res = adapter.reserve(
        purpose="execution",
        principal="a",
        operation="reason",
        estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
        max_tokens=10,
        idempotency_key="k-1",
    )
    adapter.settle(res, BudgetVector(compute_units=2, wall_ms=20, usd=0.02), idempotency_key="k-1")
    assert any(v["violation"] == "over_reserved" for v in notifications)
    assert any(v.kind == "over_reserved" for v in adapter.ledger.violations)


def test_settle_is_idempotent(adapter: LedgerAdapter):
    res = adapter.reserve(
        purpose="execution",
        principal="a",
        operation="reason",
        estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
        max_tokens=10,
        idempotency_key="k-1",
    )
    actual = BudgetVector(compute_units=1, wall_ms=5, usd=0.005)
    first = adapter.settle(res, actual, idempotency_key="k-1")
    second = adapter.settle(res, actual, idempotency_key="k-1")
    assert first == second
    assert adapter.spent("execution") == actual


def test_expired_lease_is_reclaimed(adapter: LedgerAdapter, clock):
    res = adapter.reserve(
        purpose="exploration",
        principal="a",
        operation="search",
        estimate=BudgetVector(compute_units=5, wall_ms=10, usd=0.05),
        max_tokens=10,
        idempotency_key="k-1",
        ttl_ms=100,
    )
    assert adapter.remaining("exploration").compute_units == pytest.approx(150 - 5)
    clock.advance(101)
    reclaimed = adapter.reclaim_expired()
    assert res.lease_id in reclaimed
    assert adapter.remaining("exploration").compute_units == pytest.approx(150)


def test_reserve_is_idempotent(adapter: LedgerAdapter):
    r1 = adapter.reserve(
        purpose="execution",
        principal="a",
        operation="x",
        estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
        max_tokens=10,
        idempotency_key="k-1",
    )
    r2 = adapter.reserve(
        purpose="execution",
        principal="a",
        operation="x",
        estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
        max_tokens=10,
        idempotency_key="k-1",
    )
    assert r1.lease_id == r2.lease_id
    assert adapter.remaining("execution").compute_units == pytest.approx(500 - 1)
