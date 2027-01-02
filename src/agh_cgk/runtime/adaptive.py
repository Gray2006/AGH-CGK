"""Optional host scheduling from independently settled historical measurements."""

import sqlite3
from dataclasses import dataclass
from time import monotonic_ns

from .estimate import Cost, DurableCostHistory, Workload
from .scheduler import Candidate, Scheduler, ScheduleResult


@dataclass(frozen=True)
class Prediction:
    route: str
    expected: Cost
    sample_count: int
    from_history: bool


@dataclass(frozen=True)
class AdaptiveResult:
    result: ScheduleResult
    predictions: tuple[Prediction, ...]
    scheduler_elapsed_ms: int
    total_elapsed_ms: int
    observation: str


class AdaptiveScheduler:
    """Rank by verified past costs, never reduce hard limits or auto-promote.

    The host binds route identities and floors before the request. A history
    outage is not a provider retry. A successful invocation remains successful
    if recording its subsequent measurement fails.
    """

    def __init__(self, scheduler: Scheduler, history: DurableCostHistory):
        if not isinstance(scheduler, Scheduler) or not isinstance(history, DurableCostHistory):
            raise TypeError("explicit scheduler and history required")
        if scheduler.ledger is not history.ledger:
            raise ValueError("cost history must use the same protected ledger instance")
        self.scheduler = scheduler
        self.history = history

    def run(
        self,
        operation,
        candidates,
        workloads,
        floors,
        *,
        quality,
        budget,
        deadline_ms,
        background=False,
        allow_capacity_fallback=False,
        authorized_learning=False,
    ):
        overall_start = monotonic_ns()
        rows = tuple(candidates)
        if not rows or any(type(c) is not Candidate for c in rows):
            raise ValueError("explicit host candidates required")
        names = {c.route.name for c in rows}
        if (
            len(names) != len(rows)
            or set(workloads) != names
            or set(floors) != names
            or any(type(w) is not Workload for w in workloads.values())
            or len(set(workloads.values())) != len(names)
            or any(type(f) is not Cost for f in floors.values())
            or type(authorized_learning) is not bool
        ):
            raise ValueError("unique route workload and estimate floor contracts required")
        for c in rows:
            floor = floors[c.route.name]
            if floor.tokens > c.route.tokens or floor.latency_ms > c.route.latency_ms:
                raise ValueError("cost floor exceeds route hard bounds")
        measured = self.history.estimate_many({workloads[n]: floors[n] for n in names})
        predictions = []
        for c in rows:
            n = c.route.name
            estimate, count = measured[workloads[n]]
            known = count >= self.history.minimum_samples
            if not known:
                estimate = Cost(c.route.tokens, c.route.latency_ms)
            predictions.append(Prediction(n, estimate, count, known))
        start = monotonic_ns()
        actual = self.scheduler.run(
            operation,
            rows,
            quality=quality,
            budget=budget,
            deadline_ms=deadline_ms,
            background=background,
            allow_capacity_fallback=allow_capacity_fallback,
            estimates={p.route: p.expected for p in predictions},
        )
        elapsed = (monotonic_ns() - start + 999999) // 1000000
        observation = "not-authorized"
        if authorized_learning:
            if actual.route is None or actual.state != "settled":
                observation = "unsettled"
            elif actual.preparation_failures:
                # The measured time includes failed attempts from other routes,
                # so it does not train a single route's normal history.
                observation = "mixed-preparation"
            else:
                try:
                    recorded = self.history.record(workloads[actual.route], operation, elapsed, verified=True)
                    observation = "recorded" if recorded else "already-recorded"
                except (OSError, ValueError, RuntimeError, sqlite3.Error):
                    observation = "record-unavailable"
        total_elapsed = (monotonic_ns() - overall_start + 999999) // 1000000
        return AdaptiveResult(actual, tuple(predictions), elapsed, total_elapsed, observation)
