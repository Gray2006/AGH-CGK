"""Contract tests: only public AGH surface, event schema compatibility, package versioning."""

from __future__ import annotations

import ast
from pathlib import Path

from agh_cgk.events.models import EVENT_SCHEMA_VERSION, PURPOSES
from agh_cgk.events.schema import EVENT_REQUIRED_FIELDS, KNOWN_EVENT_TYPES

SRC = Path(__file__).resolve().parents[2] / "src" / "agh_cgk"
ADAPTERS = SRC / "adapters"

REQUIRED_EVENTS = {
    "question.created",
    "question.closed",
    "search.reserved",
    "search.completed",
    "evidence.signed",
    "hypothesis.proposed",
    "hypothesis.arbitrated",
    "reasoning.step",
    "reasoning.deferred",
    "memory.written",
    "memory.retrieved",
    "persona.updated",
    "proactive.triggered",
    "response.rendered",
    "sycophancy.flagged",
    "performative_depth.flagged",
    "skill.candidate",
    "skill.verified",
    "skill.promoted",
    "skill.rolled_back",
    "update_lease.granted",
    "update_lease.settled",
    "budget.exceeded",
    "crisis.detected",
    "crisis.escalated",
    "boundary.violated",
    "dependency.risk.flagged",
}


def test_all_required_event_types_are_in_schema():
    assert REQUIRED_EVENTS <= KNOWN_EVENT_TYPES


def test_every_event_has_required_payload_fields():
    for event_type, fields in EVENT_REQUIRED_FIELDS.items():
        assert fields, event_type


def test_schema_version_and_purposes():
    assert EVENT_SCHEMA_VERSION == "1.0"
    assert set(PURPOSES) == {"exploration", "execution", "update", "proactive", "rendering", "distillation"}


def test_only_adapters_import_agh():
    """Contract: AGH private modules are only touched behind adapters."""
    allowed = {
        "agh",
        "agh.arena",
        "agh.audit",
        "agh.contracts",
        "agh.crypto",
        "agh.eventlog",
        "agh.governance",
        "agh.ledger",
    }
    offenders: list[str] = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            modules: list[str] = []
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names if alias.name == "agh" or alias.name.startswith("agh.")]
            elif (
                isinstance(node, ast.ImportFrom)
                and node.module
                and (node.module == "agh" or node.module.startswith("agh."))
            ):
                modules = [node.module]
            for module in modules:
                if module not in allowed or path.parent != ADAPTERS:
                    offenders.append(f"{path.name}:{module}")
    assert offenders == [], offenders


def test_no_network_or_real_model_calls_in_source():
    import re

    forbidden = [
        r"\brequests\.",
        r"\burllib\.request",
        r"\bhttpx\.",
        r"\bopenai\.",
        r"\bAnthropic",
        r"\bsocket\.",
    ]
    # Network is only allowed inside the opt-in real adapters (llm_real, real_sources),
    # which stay disabled unless real-run env vars are set.
    allowed_network = ("llm_real", "real_sources")
    hits: list[str] = []
    for path in SRC.rglob("*.py"):
        if any(part in allowed_network for part in path.parts):
            continue
        text = path.read_text(encoding="utf-8")
        for pattern in forbidden:
            if re.search(pattern, text):
                hits.append(f"{path.name}:{pattern}")
    assert hits == [], hits


def test_agh_public_contract_smoke():
    from agh_cgk.adapters import AGHAdapter

    result = AGHAdapter.smoke()
    assert result["state"] == "PROPOSED"
    assert result["agh"].split(".")[0].isdigit()
    assert result["schema"].startswith("agh-")
