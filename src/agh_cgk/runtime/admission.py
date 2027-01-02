"""Bounded local ready queue over the host's resource reservation pool.

A waiting task can age; protected foreground capacity is never lent to
background. Only explicitly checkpoint-safe *local computation* can yield.
No OS preemption, remote cancellation, or replay of external effects.
"""

from dataclasses import dataclass
from threading import RLock

from .budget import BudgetUnavailable, LeaseConflict, _identifier, _integer
from .capacity import Capacity, CapacityPool


@dataclass(frozen=True)
class Request:
    task_id: str
    demand: Capacity
    arrival_ms: int
    deadline_ms: int
    priority: int = 0
    background: bool = False
    checkpoint_safe_local: bool = False

    def __post_init__(self):
        _identifier(self.task_id)
        if type(self.demand) is not Capacity:
            raise ValueError("typed host demand required")
        for x in (self.arrival_ms, self.deadline_ms, self.priority):
            _integer(x)
        if self.deadline_ms < self.arrival_ms or self.priority > 100:
            raise ValueError("invalid time or priority")
        if type(self.background) is not bool or type(self.checkpoint_safe_local) is not bool:
            raise ValueError("explicit queue attributes required")


class AdmissionQueue:
    """One local trusted host queue; does not own provider token reservations."""

    def __init__(self, pool: CapacityPool, *, maximum_pending=512, aging_ms=500, maximum_ids=100000):
        _integer(maximum_pending, positive=True)
        _integer(aging_ms, positive=True)
        _integer(maximum_ids, positive=True)
        if maximum_ids < maximum_pending:
            raise ValueError("lifetime bound smaller than pending limit")
        self.pool = pool
        self.maximum_pending = maximum_pending
        self.maximum_ids = maximum_ids
        self.aging_ms = aging_ms
        self._pending = {}
        self._active = {}
        self._finished = set()
        self._not_before = {}
        self._lock = RLock()

    def submit(self, req: Request):
        if type(req) is not Request:
            raise ValueError("typed request required")
        with self._lock:
            if req.task_id in self._pending or req.task_id in self._active or req.task_id in self._finished:
                raise LeaseConflict("duplicate task id")
            if len(self._pending) >= self.maximum_pending:
                raise BudgetUnavailable("ready queue full")
            if len(self._pending) + len(self._active) + len(self._finished) >= self.maximum_ids:
                raise BudgetUnavailable("queue epoch identity capacity reached")
            self._pending[req.task_id] = req

    def next(self, *, now_ms: int):
        _integer(now_ms)
        with self._lock:
            expired = tuple(sorted(k for k, r in self._pending.items() if r.deadline_ms < now_ms))
            for k in expired:
                del self._pending[k]
                self._not_before.pop(k, None)
                self._finished.add(k)
            available = [
                r
                for r in self._pending.values()
                if r.arrival_ms <= now_ms and self._not_before.get(r.task_id, 0) <= now_ms
            ]

            def key(r):
                age = min(100, (now_ms - r.arrival_ms) // self.aging_ms)
                # Foreground always first where capacity actually admits it.
                # Background aging changes order *within* background, not its quota.
                return (
                    r.background,
                    -(r.priority + age if r.background else r.priority),
                    r.deadline_ms,
                    r.arrival_ms,
                    r.task_id,
                )

            for req in sorted(available, key=key):
                try:
                    self.pool.acquire(req.task_id, req.demand, background=req.background)
                except BudgetUnavailable:
                    continue
                self._active[req.task_id] = req
                del self._pending[req.task_id]
                self._not_before.pop(req.task_id, None)
                return {"admitted": req, "expired": expired}
            return {"admitted": None, "expired": expired}

    def finish(self, task_id):
        _identifier(task_id)
        with self._lock:
            if task_id not in self._active:
                raise LeaseConflict("task not active")
            self.pool.release(task_id)
            del self._active[task_id]
            self._finished.add(task_id)

    def cancel_waiting(self, task_id):
        _identifier(task_id)
        with self._lock:
            if task_id not in self._pending:
                raise LeaseConflict("only waiting tasks can cancel here")
            del self._pending[task_id]
            self._not_before.pop(task_id, None)
            self._finished.add(task_id)

    def defer_before_dispatch(self, task_id, *, not_before_ms, absence_verified: bool):
        """Trusted local wrapper requeues only a proven absent durable attempt."""
        if absence_verified is not True:
            raise PermissionError("verified pre-dispatch denial required")
        _identifier(task_id)
        _integer(not_before_ms)
        with self._lock:
            req = self._active.get(task_id)
            if req is None or not_before_ms > req.deadline_ms:
                raise LeaseConflict("cannot defer expired or inactive request")
            if len(self._pending) >= self.maximum_pending:
                raise BudgetUnavailable("cannot requeue denied reservation")
            self.pool.release(task_id)
            del self._active[task_id]
            self._pending[task_id] = req
            self._not_before[task_id] = not_before_ms

    def yield_checkpoint(self, task_id, *, checkpoint_verified: bool):
        """Return a local task to queue without granting remote replay permission."""
        if checkpoint_verified is not True:
            raise PermissionError("host-verified safe checkpoint required")
        _identifier(task_id)
        with self._lock:
            if task_id not in self._active or not self._active[task_id].checkpoint_safe_local:
                raise LeaseConflict("active operation is not checkpoint-safe local compute")
            if len(self._pending) >= self.maximum_pending:
                raise BudgetUnavailable("cannot queue checkpoint")
            req = self._active[task_id]
            self.pool.release(task_id)
            del self._active[task_id]
            self._pending[task_id] = req

    def status(self):
        with self._lock:
            return {
                "pending": tuple(sorted(self._pending)),
                "active": tuple(sorted(self._active)),
                "completed_count": len(self._finished),
            }
