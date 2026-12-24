"""Framework-agnostic governed tool wrapper.

Design: a framework calls a tool; the wrapper checks for a pre-authorised
`FrameworkRun` (budget reservation) and calls the tool under that lease. Every
call emits a signed event (`tool.called`, or `tool.denied` when the framework
tries to bypass pre-authorisation). Retries by the framework reuse the same
idempotency key, so the budget is only charged once.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ...ledger_adapter.adapter import Reservation
from ..agh_adapter import BudgetVector, sha256_hex


class GovernanceDenied(Exception):
    def __init__(self, tool_name: str, reason: str) -> None:
        super().__init__(f"tool {tool_name} denied: {reason}")
        self.tool_name = tool_name
        self.reason = reason


@dataclass(frozen=True)
class ToolSpec:
    name: str
    fn: Callable[..., Any]
    purpose: str = "execution"
    estimate_tokens: int = 200
    max_tokens: int = 128
    description: str = ""


@dataclass
class FrameworkRun:
    """One governed framework run: holds the context and emits signed events."""

    ctx: Any
    framework: str
    entrypoint: str = ""
    _step: int = field(default=0, init=False, repr=False)

    def _emit(self, event_type: str, payload: dict[str, Any], *, purpose: str, subject: str) -> Any:
        return self.ctx.emit(
            event_type,
            payload,
            purpose=purpose,
            idempotency_key=f"{event_type}:{self.framework}:{subject}",
        )

    def note_invocation(self, tool_name: str, idempotency_key: str) -> None:
        self._emit(
            "framework.invoked",
            {
                "framework": self.framework,
                "entrypoint": self.entrypoint,
                "tool_name": tool_name,
                "idempotency_key": idempotency_key,
            },
            purpose="execution",
            subject=idempotency_key,
        )

    def reserve_tool(
        self,
        *,
        tool_name: str,
        purpose: str,
        estimate_tokens: int,
        max_tokens: int,
        idempotency_key: str,
        session_id: str | None = None,
    ) -> Reservation:
        return self.ctx.adapter.reserve(
            purpose=purpose,
            principal=f"framework/{self.framework}",
            operation=f"tool:{tool_name}",
            estimate=BudgetVector(compute_units=float(estimate_tokens), wall_ms=2000, usd=0.0),
            max_tokens=max_tokens,
            idempotency_key=idempotency_key,
            session_id=session_id or self.ctx.session_id,
            ttl_ms=60_000,
        )

    def record_call(
        self,
        *,
        tool_name: str,
        args: dict[str, Any],
        result: Any,
        lease_id: str,
        latency_ms: int,
        ok: bool,
        purpose: str,
    ) -> None:
        self._step += 1
        self._emit(
            "tool.called",
            {
                "tool_name": tool_name,
                "args_hash": sha256_hex(args),
                "result_hash": sha256_hex({"result": str(result)}),
                "lease_id": lease_id,
                "latency_ms": int(latency_ms),
                "ok": bool(ok),
                "framework": self.framework,
            },
            purpose=purpose,
            subject=f"{tool_name}:{lease_id}",
        )

    def record_denial(self, *, tool_name: str, reason: str, lease_id: str, purpose: str) -> None:
        self._emit(
            "tool.denied",
            {"tool_name": tool_name, "reason": reason, "lease_id": lease_id, "framework": self.framework},
            purpose=purpose,
            subject=f"{tool_name}:{self._step}:{reason}",
        )


@dataclass
class GovernedTool:
    """Makes a framework tool call go through CGK pre-authorisation + audit."""

    run: FrameworkRun
    spec: ToolSpec

    def __call__(self, *args: Any, idempotency_key: str | None = None, **kwargs: Any) -> Any:
        key = idempotency_key or f"{self.spec.name}-{uuid.uuid4().hex[:8]}"
        self.run.note_invocation(self.spec.name, key)
        try:
            reservation = self.run.reserve_tool(
                tool_name=self.spec.name,
                purpose=self.spec.purpose,
                estimate_tokens=self.spec.estimate_tokens,
                max_tokens=self.spec.max_tokens,
                idempotency_key=key,
            )
        except Exception as exc:
            self.run.record_denial(
                tool_name=self.spec.name,
                reason=str(exc)[:200],
                lease_id="",
                purpose=self.spec.purpose,
            )
            raise GovernanceDenied(self.spec.name, str(exc)) from exc
        started = time.perf_counter()
        ok = False
        result: Any = None
        try:
            result = self.spec.fn(*args, **kwargs)
            ok = True
            return result
        finally:
            latency_ms = int((time.perf_counter() - started) * 1000)
            self.run.record_call(
                tool_name=self.spec.name,
                args={"args": [str(a) for a in args], "kwargs": sorted(kwargs)},
                result=result if ok else None,
                lease_id=reservation.public_id,
                latency_ms=latency_ms,
                ok=ok,
                purpose=self.spec.purpose,
            )
            self.run.ctx.adapter.settle(
                reservation,
                BudgetVector(compute_units=1, wall_ms=10, usd=0.0),
                idempotency_key=key + ":settle",
                session_id=self.run.ctx.session_id,
            )


def build_governed_tools(run: FrameworkRun, specs: list[ToolSpec]) -> dict[str, GovernedTool]:
    return {spec.name: GovernedTool(run, spec) for spec in specs}


# ---------------------------------------------------------------- framework shapes


def langgraph_node(run: FrameworkRun, spec: ToolSpec) -> Callable[[dict[str, Any]], dict[str, Any]]:
    """LangGraph node: takes/returns state dict; governed by CGK."""
    tool = GovernedTool(run, spec)

    def node(state: dict[str, Any]) -> dict[str, Any]:
        key = state.get("cgk_idempotency_key") or f"{spec.name}-node"
        result = tool(**state.get("args", {}), idempotency_key=key)
        return {**state, "result": result}

    return node


def crewai_tools(run: FrameworkRun, specs: list[ToolSpec]) -> list[Any]:
    """CrewAI-style tool list: each item exposes `.name` and `.run(...)`."""
    tools: list[Any] = []
    for spec in specs:
        wrapped = GovernedTool(run, spec)
        marker = type("CrewAIGovernedTool", (), {"name": spec.name, "run": wrapped.__call__})
        tools.append(marker())
    return tools


def autogen_function(run: FrameworkRun, spec: ToolSpec) -> dict[str, Any]:
    """AutoGen-style function schema entry with a governed handler."""
    tool = GovernedTool(run, spec)
    return {
        "name": spec.name,
        "description": spec.description or spec.name,
        "callable": lambda **kwargs: tool(idempotency_key=kwargs.pop("cgk_idempotency_key", None), **kwargs),
    }
