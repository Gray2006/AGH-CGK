"""Shared fixtures: deterministic clock, signing keys, AGH budget."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector
from agh.ledger import Ledger

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.signing import EventKeyRing
from agh_cgk.ledger_adapter import LedgerAdapter


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def ring() -> EventKeyRing:
    return EventKeyRing({"cgk": b"test-secret-key"})


@pytest.fixture
def budget() -> BudgetVector:
    return BudgetVector(compute_units=1000, wall_ms=60_000, usd=10.0)


@pytest.fixture
def adapter(clock: FakeClock, budget: BudgetVector) -> LedgerAdapter:
    ledger = Ledger(budget, clock=clock.now_ms)
    return LedgerAdapter(ledger, clock=clock)
