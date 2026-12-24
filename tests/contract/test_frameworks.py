"""Framework adapter tests: governed tools, retries, two framework styles."""

from __future__ import annotations

import pytest

from agh_cgk.adapters.frameworks import (
    FrameworkRun,
    GovernanceDenied,
    ToolSpec,
    autogen_function,
    build_governed_tools,
    crewai_tools,
    langgraph_node,
)
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext


def _run(framework: str = "langgraph") -> tuple[FrameworkRun, CGKContext]:
    ctx = CGKContext(clock=FakeClock())
    return FrameworkRun(ctx=ctx, framework=framework, entrypoint="start"), ctx


def test_langgraph_node_routes_tool_through_budget_and_events():
    run, ctx = _run("langgraph")
    spec = ToolSpec(
        name="search_docs", fn=lambda query: f"results for {query}", purpose="exploration", estimate_tokens=50
    )
    node = langgraph_node(run, spec)
    out = node({"args": {"query": "sky"}, "cgk_idempotency_key": "k-1"})
    assert out["result"] == "results for sky"
    types = [e.event_type for e in ctx.store.events]
    assert "framework.invoked" in types
    assert "tool.called" in types
    assert ctx.adapter.spent("exploration").compute_units >= 1
    called = next(e for e in ctx.store.events if e.event_type == "tool.called")
    assert called.payload["framework"] == "langgraph"
    assert called.payload["ok"] is True
    assert called.payload["lease_id"].startswith("lease-")


def test_retry_with_same_idempotency_key_does_not_double_charge():
    run, ctx = _run("langgraph")
    spec = ToolSpec(name="search_docs", fn=lambda query: "ok", purpose="exploration", estimate_tokens=50)
    tool = build_governed_tools(run, [spec])["search_docs"]
    tool("a", idempotency_key="same")
    tool("a", idempotency_key="same")
    assert ctx.adapter.spent("exploration").compute_units == pytest.approx(1.0)


def test_framework_cannot_call_tool_when_budget_cap_exhausted():
    run, ctx = _run("crewai")
    # proactive cap is 5% of 1000 = 50
    spec = ToolSpec(name="ping", fn=lambda: "pong", purpose="proactive", estimate_tokens=100)
    tool = build_governed_tools(run, [spec])["ping"]
    with pytest.raises(GovernanceDenied):
        tool(idempotency_key="k-1")
    types = [e.event_type for e in ctx.store.events]
    assert "tool.denied" in types
    assert ctx.adapter.spent("proactive").compute_units == 0


def test_crewai_tool_list_is_callable_and_governed():
    run, ctx = _run("crewai")
    specs = [ToolSpec(name="lookup", fn=lambda value: value.upper(), purpose="execution")]
    tools = crewai_tools(run, specs)
    assert tools[0].name == "lookup"
    assert tools[0].run("abc", idempotency_key="k-2") == "ABC"
    assert any(e.event_type == "tool.called" for e in ctx.store.events)


def test_autogen_function_schema_entry_is_callable():
    run, ctx = _run("autogen")
    spec = ToolSpec(name="echo", fn=lambda value: value, purpose="execution", description="echo a value")
    entry = autogen_function(run, spec)
    assert entry["name"] == "echo"
    assert entry["callable"](value="hi", cgk_idempotency_key="k-3") == "hi"
    assert any(e.event_type == "tool.called" for e in ctx.store.events)


def test_at_least_two_framework_styles_are_wired_simultaneously():
    ctx = CGKContext(clock=FakeClock())
    lg = FrameworkRun(ctx=ctx, framework="langgraph", entrypoint="start")
    cr = FrameworkRun(ctx=ctx, framework="crewai", entrypoint="kickoff")
    langgraph_node(lg, ToolSpec(name="a", fn=lambda: 1, purpose="execution"))({})
    crewai_tools(cr, [ToolSpec(name="b", fn=lambda: 2, purpose="execution")])[0].run(idempotency_key="k-b")
    frameworks = {e.payload["framework"] for e in ctx.store.events if e.event_type == "framework.invoked"}
    assert {"langgraph", "crewai"} <= frameworks
    assert ctx.store.verify() is True
