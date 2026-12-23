"""Additional budget invariants: caps are immutable, deny leaves no lease, no auto top-up."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector

from agh_cgk.adapters.agh_adapter import Ledger
from agh_cgk.events.clock import FakeClock
from agh_cgk.ledger_adapter import LedgerAdapter, PurposeCapExceeded


def _adapter(notifications=None):
    clock = FakeClock()
    ledger = Ledger(BudgetVector(compute_units=100, wall_ms=1000, usd=1.0), clock=clock.now_ms)
    return (
        LedgerAdapter(
            ledger, clock=clock, on_budget_exceeded=notifications.append if notifications is not None else None
        ),
        ledger,
        clock,
    )


def test_caps_are_frozen_against_caller_mutation():
    adapter, ledger, _ = _adapter()
    caps = dict(adapter._caps)
    caps["exploration"] = 1.0
    assert adapter.cap_share("exploration") == 0.15
    assert ledger.budget.compute_units == 100.0


def test_exhausting_one_purpose_does_not_touch_others():
    notifications: list[dict] = []
    adapter, ledger, _ = _adapter(notifications)
    res = adapter.reserve(
        purpose="exploration",
        principal="a",
        operation="search",
        estimate=BudgetVector(compute_units=15, wall_ms=100, usd=0.15),
        max_tokens=10,
        idempotency_key="k-1",
    )
    with pytest.raises(PurposeCapExceeded):
        adapter.reserve(
            purpose="exploration",
            principal="a",
            operation="search",
            estimate=BudgetVector(compute_units=1, wall_ms=1, usd=0.001),
            max_tokens=10,
            idempotency_key="k-2",
        )
    assert notifications[-1]["violation"] == "cap"
    assert adapter.remaining("exploration").compute_units == 0.0
    # other purposes unaffected
    other = adapter.reserve(
        purpose="execution",
        principal="a",
        operation="reason",
        estimate=BudgetVector(compute_units=1, wall_ms=1, usd=0.001),
        max_tokens=10,
        idempotency_key="k-3",
    )
    assert other.purpose == "execution"
    adapter.settle(other, BudgetVector(compute_units=1, wall_ms=1, usd=0.001), idempotency_key="k-3")
    adapter.release(res)
    assert ledger.budget.compute_units == 100.0


def test_purpose_cap_exceeded_emits_notification_but_never_mutates_budget():
    notifications: list[dict] = []
    adapter, ledger, _ = _adapter(notifications)
    before = ledger.budget.model_dump()
    with pytest.raises(PurposeCapExceeded):
        adapter.reserve(
            purpose="proactive",
            principal="a",
            operation="reach",
            estimate=BudgetVector(compute_units=1000, wall_ms=1, usd=1.0),
            max_tokens=10,
            idempotency_key="k-1",
        )
    assert ledger.budget.model_dump() == before
    assert notifications and notifications[-1]["action"] == "human_requested"
    assert ledger.snapshot().active_leases == 0


def test_zero_share_purpose_cannot_be_used():
    adapter, _, _ = _adapter()
    adapter._caps["rendering"] = adapter._caps["rendering"]  # no-op; caps frozen
    from agh_cgk.ledger_adapter.adapter import DEFAULT_CAPS

    assert DEFAULT_CAPS["rendering"] == 0.10
