"""Purpose-scoped budget reservations over `agh.ledger.Ledger`.

The AGH Ledger has no `purpose` parameter; the contract encodes purpose in the
owner string (`purpose:<purpose>:<principal>:<operation>`) and keeps purpose
caps in the consumer. Over-cap is a hard stop (no auto top-up, cap is frozen).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import BudgetExceeded, BudgetVector, Lease, Ledger
from ..events.clock import Clock, SystemClock
from ..events.models import PURPOSES
from ..events.store import IdempotencyConflict

DEFAULT_CAPS: dict[str, float] = {
    "exploration": 0.15,
    "execution": 0.50,
    "update": 0.15,
    "proactive": 0.05,
    "rendering": 0.10,
    "distillation": 0.05,
}


def _sub(a: BudgetVector, b: BudgetVector) -> BudgetVector:
    return BudgetVector(
        compute_units=max(0.0, a.compute_units - b.compute_units),
        wall_ms=max(0, a.wall_ms - b.wall_ms),
        usd=max(0.0, a.usd - b.usd),
    )


class PurposeCapExceeded(Exception):
    def __init__(self, purpose: str, requested: BudgetVector, available: BudgetVector) -> None:
        super().__init__(
            f"purpose cap exceeded for {purpose}: requested {requested.model_dump()}, "
            f"available {available.model_dump()}"
        )
        self.purpose = purpose
        self.requested = requested
        self.available = available


@dataclass
class Reservation:
    purpose: str
    lease_id: str
    key: str
    lease: Lease
    public_id: str = ""


@dataclass
class LedgerAdapter:
    """Wraps an AGH Ledger with purpose caps and frozen cap values."""

    ledger: Ledger
    caps: Mapping[str, float] | None = None
    clock: Clock | None = None
    on_budget_exceeded: Callable[[dict[str, Any]], None] | None = None
    _caps: dict[str, float] = field(init=False, repr=False)
    _reserved_by_purpose: dict[str, BudgetVector] = field(init=False, repr=False)
    _committed_by_purpose: dict[str, BudgetVector] = field(init=False, repr=False)
    _reservations: dict[str, Reservation] = field(init=False, repr=False)
    _by_key: dict[str, str] = field(init=False, repr=False)
    _settled_keys: dict[str, BudgetVector] = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._caps = dict(DEFAULT_CAPS if self.caps is None else self.caps)
        if set(self._caps) - set(PURPOSES):
            raise ValueError(f"unknown purpose in caps: {set(self._caps) - set(PURPOSES)}")
        total = sum(self._caps.values())
        if total > 1.0 + 1e-9:
            raise ValueError(f"purpose caps sum to {total} > 1.0")
        self.clock = self.clock or SystemClock()
        self._reserved_by_purpose = {p: BudgetVector() for p in PURPOSES}
        self._committed_by_purpose = {p: BudgetVector() for p in PURPOSES}
        self._reservations = {}
        self._by_key = {}
        self._settled_keys = {}

    def cap_vector(self, purpose: str) -> BudgetVector:
        share = self._caps.get(purpose, 0.0)
        budget = self.ledger.budget
        return BudgetVector(
            compute_units=budget.compute_units * share,
            wall_ms=int(budget.wall_ms * share),
            usd=budget.usd * share,
        )

    def purpose_available(self, purpose: str) -> BudgetVector:
        cap = self.cap_vector(purpose)
        used = self._committed_by_purpose[purpose] + self._reserved_by_purpose[purpose]
        return _sub(cap, used)

    def _notify(self, info: dict[str, Any]) -> None:
        if self.on_budget_exceeded:
            self.on_budget_exceeded(info)

    def reclaim_expired(self) -> list[str]:
        """Release expired leases (TTL) from purpose accounting. Never adds budget."""
        expired = self.ledger.reconcile(now_ms=self.clock.now_ms())
        reclaimed: list[str] = []
        for lease_id in expired:
            res = self._reservations.get(lease_id)
            if res is None:
                continue
            self._reserved_by_purpose[res.purpose] = _sub(self._reserved_by_purpose[res.purpose], res.lease.reserved)
            reclaimed.append(lease_id)
        return reclaimed

    def reserve(
        self,
        *,
        purpose: str,
        principal: str,
        operation: str,
        estimate: BudgetVector,
        max_tokens: int,
        idempotency_key: str,
        session_id: str = "default",
        ttl_ms: int = 60_000,
    ) -> Reservation:
        if purpose not in PURPOSES:
            raise ValueError(f"unknown purpose: {purpose}")
        if max_tokens <= 0:
            raise ValueError("max_tokens must be positive: pre-authorization required")
        if ttl_ms <= 0:
            raise ValueError("ttl_ms must be positive")
        self.reclaim_expired()
        key = f"{session_id}:{idempotency_key}:reserve"
        owner = f"purpose:{purpose}:{principal}:{operation}"
        existing_id = self._by_key.get(key)
        if existing_id is not None:
            existing = self._reservations[existing_id]
            same = (
                existing.purpose == purpose
                and existing.lease.owner == owner
                and existing.lease.max_tokens == max_tokens
                and existing.lease.reserved == estimate
            )
            if not same:
                raise IdempotencyConflict(f"reservation key reused with different parameters: {key}")
            return existing
        available = self.purpose_available(purpose)
        if not estimate.le(available):
            self._notify(
                {
                    "purpose": purpose,
                    "lease_id": None,
                    "requested": estimate.model_dump(),
                    "available": available.model_dump(),
                    "violation": "cap",
                    "action": "human_requested",
                }
            )
            raise PurposeCapExceeded(purpose, estimate, available)
        try:
            lease = self.ledger.reserve(
                owner=owner,
                reserved=estimate,
                max_tokens=max_tokens,
                key=key,
                ttl_ms=ttl_ms,
            )
        except BudgetExceeded as exc:
            self._notify(
                {
                    "purpose": purpose,
                    "lease_id": None,
                    "requested": exc.needed.model_dump(),
                    "available": exc.available.model_dump(),
                    "violation": "over_budget",
                    "action": "halted",
                }
            )
            raise
        # Deterministic public lease id for replayable events; AGH's random
        # lease id stays internal to the adapter.
        from ..adapters.agh_adapter import sha256_hex

        public_id = "lease-" + sha256_hex({"session_id": session_id, "key": key, "purpose": purpose})[:16]
        res = Reservation(purpose=purpose, lease_id=lease.lease_id, key=key, lease=lease, public_id=public_id)
        self._reservations[lease.lease_id] = res
        self._by_key[key] = lease.lease_id
        self._reserved_by_purpose[purpose] = self._reserved_by_purpose[purpose] + estimate
        return res

    def settle(
        self,
        reservation: Reservation,
        actual: BudgetVector,
        idempotency_key: str,
        session_id: str = "default",
    ) -> BudgetVector:
        key = f"{session_id}:{idempotency_key}:settle"
        if key in self._settled_keys:
            return self._settled_keys[key]
        if reservation.lease.settled:
            raise ValueError(f"lease already settled or expired: {reservation.lease_id}")
        before_violations = len(self.ledger.violations)
        settled = self.ledger.settle(reservation.lease_id, actual, key=key)
        purpose = reservation.purpose
        self._reserved_by_purpose[purpose] = _sub(self._reserved_by_purpose[purpose], reservation.lease.reserved)
        self._committed_by_purpose[purpose] = self._committed_by_purpose[purpose] + settled
        self._settled_keys[key] = settled
        for violation in self.ledger.violations[before_violations:]:
            self._notify(
                {
                    "purpose": purpose,
                    "lease_id": reservation.lease_id,
                    "requested": violation.detail.get("reserved", {}),
                    "available": violation.detail.get("actual", violation.detail.get("committed", {})),
                    "violation": "over_reserved" if violation.kind == "over_reserved" else "over_budget",
                    "action": "halted",
                }
            )
        return settled

    def release(self, reservation: Reservation) -> None:
        self.ledger.release(reservation.lease_id)
        purpose = reservation.purpose
        self._reserved_by_purpose[purpose] = _sub(self._reserved_by_purpose[purpose], reservation.lease.reserved)

    def spent(self, purpose: str) -> BudgetVector:
        return self._committed_by_purpose[purpose]

    def remaining(self, purpose: str) -> BudgetVector:
        return self.purpose_available(purpose)

    def cap_share(self, purpose: str) -> float:
        return self._caps.get(purpose, 0.0)

    def diagnostics(self) -> dict[str, Any]:
        return {
            "caps": dict(self._caps),
            "spent": {p: self._committed_by_purpose[p].model_dump() for p in PURPOSES},
            "reserved": {p: self._reserved_by_purpose[p].model_dump() for p in PURPOSES},
            "violations": len(self.ledger.violations),
        }
