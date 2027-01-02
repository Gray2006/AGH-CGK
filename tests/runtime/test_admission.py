import pytest

from agh_cgk.runtime.admission import AdmissionQueue, Request
from agh_cgk.runtime.budget import BudgetUnavailable, LeaseConflict
from agh_cgk.runtime.capacity import Capacity, CapacityPool


def test_foreground_protection_and_local_checkpoint():
    pool = CapacityPool(Capacity(local_slots=3), Capacity(local_slots=1))
    q = AdmissionQueue(pool)
    bg = Request("bg", Capacity(local_slots=2), 0, 10000, background=True, checkpoint_safe_local=True)
    fg = Request("fg", Capacity(local_slots=1), 0, 10000)
    q.submit(bg)
    assert q.next(now_ms=0)["admitted"] == bg
    q.submit(fg)
    assert q.next(now_ms=1)["admitted"] == fg
    with pytest.raises(LeaseConflict):
        q.yield_checkpoint("fg", checkpoint_verified=True)
    q.yield_checkpoint("bg", checkpoint_verified=True)
    assert q.status()["pending"] == ("bg",)
    q.finish("fg")
    assert q.next(now_ms=2)["admitted"] == bg
    q.finish("bg")
    assert pool.available().local_slots == 3
    with pytest.raises(LeaseConflict):
        q.submit(bg)


def test_waiting_expiry_priority_and_background_aging():
    pool = CapacityPool(Capacity(local_slots=1))
    q = AdmissionQueue(pool, aging_ms=10, maximum_pending=4)
    q.submit(Request("old", Capacity(local_slots=1), 0, 100, background=True))
    q.submit(Request("new", Capacity(local_slots=1), 50, 100, priority=1, background=True))
    q.submit(Request("dead", Capacity(local_slots=1), 0, 10))
    q.submit(Request("fg", Capacity(local_slots=1), 50, 100))
    with pytest.raises(BudgetUnavailable):
        q.submit(Request("extra", Capacity(local_slots=1), 50, 100))
    first = q.next(now_ms=50)
    assert first["expired"] == ("dead",)
    assert first["admitted"].task_id == "fg"
    q.finish("fg")
    assert q.next(now_ms=50)["admitted"].task_id == "old"
    q.finish("old")
    q.cancel_waiting("new")
    assert q.status()["pending"] == ()


def test_epoch_id_fence_bounded():
    pool = CapacityPool(Capacity(local_slots=1))
    q = AdmissionQueue(pool, maximum_pending=1, maximum_ids=1)
    q.submit(Request("one", Capacity(local_slots=1), 0, 10))
    q.cancel_waiting("one")
    with pytest.raises(BudgetUnavailable):
        q.submit(Request("two", Capacity(local_slots=1), 1, 10))
