"""Explicit host entry point for metered operations; no automatic model calls."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import TypeVar

from .budget import BudgetLedger, BudgetUnavailable, LeaseConflict

T = TypeVar("T")


@dataclass(frozen=True)
class Receipt:
    total_tokens: int
    receipt_id: str


class PreDispatchUnavailable(BudgetUnavailable):
    """Only a denied durable reservation before provider dispatch."""


class MeteredRuntime:
    """Call only a host-authorized operation, at most once per durable ID.

    A receipt verifier must authenticate the receipt and bind it to this
    request. An estimate, response body or locally generated ID is not proof.
    The existing CGK/AGH authorization and budget checks still apply.
    """

    def __init__(self, ledger: BudgetLedger):
        self.ledger = ledger

    def run(
        self,
        operation: str,
        bound: int,
        invoke: Callable[[], T],
        verify_receipt: Callable[[T], Receipt | None],
        *,
        pool: str = "foreground",
        signal_pre_dispatch: bool = False,
    ) -> T:
        if type(signal_pre_dispatch) is not bool:
            raise ValueError("explicit pre-dispatch signal flag required")
        try:
            lease = self.ledger.reserve(operation, bound, pool=pool)
        except BudgetUnavailable as exc:
            if signal_pre_dispatch:
                raise PreDispatchUnavailable("durable reservation unavailable before dispatch") from exc
            raise
        if lease.state != "reserved":
            raise LeaseConflict("operation already attempted; reconcile, do not repeat")
        self.ledger.dispatch(operation)
        try:
            result = invoke()
            receipt = verify_receipt(result)
            if receipt is None:
                self.ledger.mark_unknown(operation)
            else:
                self.ledger.settle(operation, receipt.total_tokens, receipt=receipt.receipt_id)
        except BaseException:
            # If the provider ran, a timeout or worker interruption is not a refund.
            self.ledger.mark_unknown(operation)
            raise
        return result
