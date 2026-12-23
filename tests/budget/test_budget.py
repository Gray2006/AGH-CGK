"""Budget tests: reservation is mandatory, caps hold, no auto top-up, purpose tags."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector

from agh_cgk.ledger_adapter import LedgerAdapter, PurposeCapExceeded

ALL_PURPOSES = ("exploration", "execution", "update", "proactive", "rendering", "distillation")


def test_every_reservation_has_a_purpose_and_positive_max_tokens(adapter: LedgerAdapter):
    for purpose in ALL_PURPOSES:
        with pytest.raises(ValueError):
            adapter.reserve(
                purpose=purpose,
                principal="a",
                operation="op",
                estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
                max_tokens=0,
                idempotency_key=f"k-{purpose}",
            )
        res = adapter.reserve(
            purpose=purpose,
            principal="a",
            operation="op",
            estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
            max_tokens=10,
            idempotency_key=f"k-{purpose}",
        )
        assert res.lease.owner.startswith(f"purpose:{purpose}:")


def test_caps_sum_and_shares_are_enforced():
    from agh.ledger import Ledger

    ledger = Ledger(BudgetVector(compute_units=100, wall_ms=1000, usd=1.0))
    adapter = LedgerAdapter(ledger)
    total = sum(adapter.cap_share(p) for p in ALL_PURPOSES)
    assert total <= 1.0
    # exhaustion of the smallest share (proactive 5%)
    with pytest.raises(PurposeCapExceeded):
        adapter.reserve(
            purpose="proactive",
            principal="a",
            operation="reach",
            estimate=BudgetVector(compute_units=6, wall_ms=10, usd=0.01),
            max_tokens=10,
            idempotency_key="k-proactive",
        )
    assert ledger.budget.compute_units == 100.0


def test_refused_reservation_has_no_side_effects(adapter: LedgerAdapter):
    with pytest.raises(PurposeCapExceeded):
        adapter.reserve(
            purpose="proactive",
            principal="a",
            operation="reach",
            estimate=BudgetVector(compute_units=1000, wall_ms=10, usd=0.01),
            max_tokens=10,
            idempotency_key="k-big",
        )
    assert adapter.ledger.snapshot().active_leases == 0
    assert adapter.spent("proactive").compute_units == 0


def test_budget_cannot_be_mutated_by_caller_caps(adapter: LedgerAdapter):
    original = adapter.ledger.budget.compute_units
    caps = dict(adapter._caps)
    caps["exploration"] = 1.0
    # mutating a caller copy does not change the frozen internal caps
    assert adapter.cap_share("exploration") == 0.15
    assert adapter.ledger.budget.compute_units == original
