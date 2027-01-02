"""Host-local, in-process resource admission; no claims about remote hardware."""

from contextlib import contextmanager
from dataclasses import dataclass, fields
from threading import RLock

from .budget import BudgetUnavailable, LeaseConflict, _identifier, _integer


@dataclass(frozen=True)
class Capacity:
    cpu_units: int = 0
    memory_bytes: int = 0
    gpu_units: int = 0
    gpu_memory_bytes: int = 0
    local_slots: int = 0

    def __post_init__(self):
        for n in self.vector:
            _integer(n)

    @property
    def vector(self):
        return tuple(getattr(self, f.name) for f in fields(self))


class CapacityPool:
    """Reservations enforce host-advertised quotas, not actual OS consumption.

    Physical limits need a host sandbox/cgroup or backend enforcement. Use one
    pool per trusted local host runtime; do not use it for third-party invoices.
    """

    def __init__(self, total: Capacity, protected: Capacity = Capacity()):
        if type(total) is not Capacity or type(protected) is not Capacity:
            raise ValueError("capacity vectors required")
        if any(a > b for a, b in zip(protected.vector, total.vector, strict=True)):
            raise ValueError("protected exceeds total")
        self.total, self.protected = total, protected
        self._active = {}
        self._used = [0] * len(total.vector)
        self._bg = [0] * len(total.vector)
        self._lock = RLock()

    def acquire(self, lease_id, demand: Capacity, *, background=False):
        _identifier(lease_id)
        if type(demand) is not Capacity or type(background) is not bool:
            raise ValueError("invalid demand")
        with self._lock:
            if lease_id in self._active:
                raise LeaseConflict("capacity lease already active")
            for i, (needed, cap, keep) in enumerate(
                zip(demand.vector, self.total.vector, self.protected.vector, strict=True)
            ):
                if self._used[i] + needed > cap or (background and self._bg[i] + needed > cap - keep):
                    raise BudgetUnavailable("local capacity unavailable")
            for i, n in enumerate(demand.vector):
                self._used[i] += n
                if background:
                    self._bg[i] += n
            self._active[lease_id] = (demand, background)

    def require_active(self, lease_id, demand: Capacity, *, background: bool):
        """Assert a caller-owned active reservation covers a selected route."""
        _identifier(lease_id)
        if type(demand) is not Capacity or type(background) is not bool:
            raise ValueError("typed reservation requirement")
        with self._lock:
            row = self._active.get(lease_id)
            if (
                row is None
                or row[1] != background
                or any(a > b for a, b in zip(demand.vector, row[0].vector, strict=True))
            ):
                raise LeaseConflict("queue reservation no longer covers route")

    def release(self, lease_id):
        _identifier(lease_id)
        with self._lock:
            if lease_id not in self._active:
                raise LeaseConflict("capacity lease not active")
            demand, background = self._active.pop(lease_id)
            for i, n in enumerate(demand.vector):
                self._used[i] -= n
                if background:
                    self._bg[i] -= n

    @contextmanager
    def hold(self, lease_id, demand, *, background=False):
        self.acquire(lease_id, demand, background=background)
        try:
            yield
        finally:
            self.release(lease_id)

    def available(self):
        with self._lock:
            return Capacity(*(cap - use for cap, use in zip(self.total.vector, self._used, strict=True)))
