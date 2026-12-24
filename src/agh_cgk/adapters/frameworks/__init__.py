"""Thin, framework-agnostic governance adapters (LangGraph / CrewAI / AutoGen style).

These adapters never replace framework orchestration. They only route the calls
that need governance (tool execution, expensive model calls, skill updates,
proactive outreach) through CGK pre-authorisation, signing and audit events.
The framework SDKs are optional: adapters operate on plain callables and dicts
so they work with any framework and can be tested without installing them.
"""

from .governed_tool import (
    FrameworkRun,
    GovernanceDenied,
    GovernedTool,
    ToolSpec,
    autogen_function,
    build_governed_tools,
    crewai_tools,
    langgraph_node,
)

__all__ = [
    "FrameworkRun",
    "GovernanceDenied",
    "GovernedTool",
    "ToolSpec",
    "autogen_function",
    "build_governed_tools",
    "crewai_tools",
    "langgraph_node",
]
