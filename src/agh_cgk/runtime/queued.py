"""Optional local ready-queue composition over the metered scheduler.

The host supplies verified candidates and a conservative demand reservation
covering every route. It never grants external authority or retries unknown
model results. No OS preemption or cross-process queue durability.
"""

from dataclasses import dataclass
from threading import RLock

from .admission import AdmissionQueue, Request
from .budget import BudgetUnavailable, _integer
from .execution import PreDispatchUnavailable
from .routing import validate_routes
from .scheduler import Candidate, Scheduler


@dataclass(frozen=True)
class QueuedJob:
    request: Request
    candidates: tuple[Candidate, ...]
    minimum_quality: int
    token_budget: int
    allow_capacity_fallback: bool = False

    def __post_init__(self):
        if (
            type(self.request) is not Request
            or type(self.candidates) is not tuple
            or not 1 <= len(self.candidates) <= 64
            or any(type(c) is not Candidate for c in self.candidates)
            or type(self.allow_capacity_fallback) is not bool
            or self.request.checkpoint_safe_local
        ):
            raise ValueError("typed bounded non-replaying queued job required")
        validate_routes(
            tuple(c.route for c in self.candidates),
            self.minimum_quality,
            self.token_budget,
            self.request.deadline_ms - self.request.arrival_ms,
        )
        if any(
            any(a > b for a, b in zip(c.demand.vector, self.request.demand.vector, strict=True))
            for c in self.candidates
        ):
            raise ValueError("queue reservation must cover every candidate")


class QueuedScheduler:
    def __init__(self, scheduler: Scheduler, *, maximum_pending=512, aging_ms=500, maximum_retries=16, retry_ms=5):
        if type(scheduler) is not Scheduler:
            raise ValueError("actual scheduler required")
        _integer(maximum_retries)
        _integer(retry_ms, positive=True)
        if maximum_retries > 64:
            raise ValueError("bounded retry limit required")
        self.maximum_retries, self.retry_ms = maximum_retries, retry_ms
        self.scheduler = scheduler
        self._queue = AdmissionQueue(scheduler.resources, maximum_pending=maximum_pending, aging_ms=aging_ms)
        self._pending = {}
        self._retries = {}
        self._lock = RLock()

    def submit(self, job: QueuedJob):
        if type(job) is not QueuedJob:
            raise ValueError("typed queued job required")
        with self._lock:
            self._queue.submit(job.request)
            self._pending[job.request.task_id] = job

    def cancel_waiting(self, task_id):
        with self._lock:
            self._queue.cancel_waiting(task_id)
            del self._pending[task_id]
            self._retries.pop(task_id, None)

    def run_next(self, *, now_ms):
        with self._lock:
            result = self._queue.next(now_ms=now_ms)
            for task in result["expired"]:
                del self._pending[task]
                self._retries.pop(task, None)
            req = result["admitted"]
            if req is None:
                return {"task": None, "expired": result["expired"], "result": None}
            job = self._pending.pop(req.task_id)
        requeued = False
        try:
            answer = self.scheduler._run_reserved(
                req.task_id,
                job.candidates,
                quality=job.minimum_quality,
                budget=job.token_budget,
                deadline_ms=req.deadline_ms - now_ms,
                background=req.background,
                allow_capacity_fallback=job.allow_capacity_fallback,
            )
            return {"task": req.task_id, "expired": result["expired"], "result": answer}
        except PreDispatchUnavailable:
            # Provider-raised errors (even with this class) cannot requeue
            # because the durable dispatched/unknown lease still exists.
            if self.scheduler.ledger.has_lease(req.task_id):
                raise
            with self._lock:
                retries = self._retries.get(req.task_id, 0)
                retry_at = now_ms + self.retry_ms
                if retries < self.maximum_retries and retry_at <= req.deadline_ms:
                    try:
                        self._queue.defer_before_dispatch(req.task_id, not_before_ms=retry_at, absence_verified=True)
                    except BudgetUnavailable:
                        pass
                    else:
                        self._pending[req.task_id] = job
                        self._retries[req.task_id] = retries + 1
                        requeued = True
                        return {"task": None, "expired": result["expired"], "result": None, "deferred": req.task_id}
            raise
        finally:
            if not requeued:
                with self._lock:
                    self._queue.finish(req.task_id)
                    self._retries.pop(req.task_id, None)

    def status(self):
        return self._queue.status()
