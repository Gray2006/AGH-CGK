"""Explicit composition of route selection, resource admission and module lifecycle."""

from collections.abc import Callable
from contextlib import ExitStack
from dataclasses import dataclass
from time import monotonic_ns
from types import MappingProxyType

from .budget import BudgetLedger, BudgetUnavailable, _identifier
from .capacity import Capacity, CapacityPool
from .execution import MeteredRuntime
from .modules import ModuleKey, ModuleRegistry
from .routing import Route, choose_route


@dataclass(frozen=True)
class Candidate:
    route: Route
    demand: Capacity
    modules: tuple[ModuleKey, ...]
    invoke: Callable
    receipt: Callable

    def __post_init__(self):
        if (
            type(self.route) is not Route
            or type(self.demand) is not Capacity
            or type(self.modules) is not tuple
            or any(type(k) is not ModuleKey for k in self.modules)
            or len(set(self.modules)) != len(self.modules)
            or not callable(self.invoke)
            or not callable(self.receipt)
        ):
            raise ValueError("invalid host candidate")


@dataclass(frozen=True)
class ScheduleResult:
    route: str | None
    result: object
    state: str
    preparation_failures: tuple[str, ...] = ()


class Scheduler:
    """Opt-in host entry point. Candidate permissions/evidence are host-verified.

    The resource registry and task pool must share the same capacity instance.
    This is a non-preemptive in-process prototype: background does not block
    protected quota but physical enforcement belongs to the host.
    """

    def __init__(self, ledger: BudgetLedger, resources: CapacityPool, modules: ModuleRegistry):
        if modules._capacity is not resources:
            raise ValueError("module and operation capacity pools differ")
        self.ledger = ledger
        self.resources = resources
        self.modules = modules
        self.meter = MeteredRuntime(ledger)

    def run(
        self,
        operation,
        candidates,
        *,
        quality,
        budget,
        deadline_ms,
        background=False,
        estimates=None,
        allow_capacity_fallback=False,
    ):
        return self._run(
            operation,
            candidates,
            quality=quality,
            budget=budget,
            deadline_ms=deadline_ms,
            background=background,
            estimates=estimates,
            allow_capacity_fallback=allow_capacity_fallback,
            pre_reserved=False,
        )

    def _run_reserved(
        self, operation, candidates, *, quality, budget, deadline_ms, background, allow_capacity_fallback
    ):
        # Only used by the trusted local queue wrapper. Capacity remains held
        # by that queue through the same durable provider settlement.
        return self._run(
            operation,
            candidates,
            quality=quality,
            budget=budget,
            deadline_ms=deadline_ms,
            background=background,
            estimates=None,
            allow_capacity_fallback=allow_capacity_fallback,
            pre_reserved=True,
        )

    def _run(
        self,
        operation,
        candidates,
        *,
        quality,
        budget,
        deadline_ms,
        background,
        estimates,
        allow_capacity_fallback,
        pre_reserved,
    ):
        _identifier(operation)
        rows = tuple(candidates)
        if (
            any(type(candidate) is not Candidate for candidate in rows)
            or type(background) is not bool
            or type(allow_capacity_fallback) is not bool
        ):
            raise ValueError("invalid candidates")

        started = monotonic_ns()

        def select(options, costs, remaining_deadline):
            if costs is None:
                return choose_route(
                    [candidate.route for candidate in options],
                    minimum_quality=quality,
                    budget=budget,
                    deadline_ms=remaining_deadline,
                )
            from .estimate import choose_cost_informed

            return choose_cost_informed(
                [candidate.route for candidate in options],
                costs,
                minimum_quality=quality,
                budget=budget,
                deadline_ms=remaining_deadline,
            )

        pending = rows
        costs = estimates
        failed_capacity = False
        failed_routes = []
        while True:
            elapsed_ms = (monotonic_ns() - started + 999999) // 1000000 if failed_capacity else 0
            if failed_capacity and elapsed_ms >= deadline_ms:
                return ScheduleResult(None, None, "capacity_unavailable", tuple(failed_routes))
            remaining_deadline = deadline_ms - elapsed_ms if failed_capacity else deadline_ms
            route = select(pending, costs, remaining_deadline)
            if route is None:
                state = "capacity_unavailable" if failed_capacity else "no_eligible_route"
                return ScheduleResult(None, None, state, tuple(failed_routes))
            selected = next(c for c in pending if c.route == route)
            with ExitStack() as stack:
                try:
                    if pre_reserved:
                        self.resources.require_active(operation, selected.demand, background=background)
                    else:
                        stack.enter_context(self.resources.hold(operation, selected.demand, background=background))
                    if allow_capacity_fallback:
                        resolved = stack.enter_context(self.modules.use_bundle(selected.modules, background=background))
                    else:
                        resolved = MappingProxyType(
                            {
                                key: stack.enter_context(self.modules.use(key, background=background))
                                for key in selected.modules
                            }
                        )
                except BudgetUnavailable:
                    if not allow_capacity_fallback:
                        raise
                    # Only local preparation failed; no durable provider
                    # reservation or invocation has been entered.
                    failed_capacity = True
                    failed_routes.append(route.name)
                    pending = tuple(c for c in pending if c.route.name != route.name)
                    if costs is not None:
                        costs = {k: v for k, v in costs.items() if k != route.name}
                    continue
                if pre_reserved:
                    # The waiting budget is passed from the queue. Recheck the
                    # measured preparation time before actual dispatch, without
                    # claiming that an active provider can be preempted.
                    spent = (monotonic_ns() - started + 999999) // 1000000
                    if spent + route.latency_ms > deadline_ms:
                        return ScheduleResult(None, None, "deadline_before_dispatch", tuple(failed_routes))
                    self.resources.require_active(operation, selected.demand, background=background)
                # Never catch provider exceptions for route fallback: an
                # unknown remote outcome has to be reconciled, not replayed.
                answer = self.meter.run(
                    operation,
                    route.tokens,
                    lambda selected=selected, resolved=resolved: selected.invoke(resolved),
                    selected.receipt,
                    pool="background" if background else "foreground",
                    signal_pre_dispatch=pre_reserved,
                )
                return ScheduleResult(route.name, answer, self.ledger.read_lease(operation).state, tuple(failed_routes))
