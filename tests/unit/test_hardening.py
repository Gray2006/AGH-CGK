"""Tests for recent hardening: immutability, cooldown, persona export, address permission."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.models import CognitiveEvent
from agh_cgk.global_ledger import GlobalLedger
from agh_cgk.governance.gate import GovernanceGate
from agh_cgk.memory import PersonaGraph
from agh_cgk.user_relation import ProactiveGovernor


def _event(session: str = "s-1", key: str = "k-1") -> CognitiveEvent:
    return CognitiveEvent(
        event_id=f"evt-{session}-{key}",
        event_type="question.created",
        schema_version="1.0",
        session_id=session,
        agent_id="a-1",
        idempotency_key=key,
        created_at="2026-01-01T00:00:00+00:00",
        purpose="exploration",
        payload={
            "question_id": "q",
            "trigger": "curiosity",
            "question": "why",
            "expected_info_gain": 0.5,
            "exploration_budget": {},
        },
    )


def test_cognitive_event_is_immutable():
    event = _event()
    with pytest.raises(ValidationError):
        event.payload = {}


def test_governor_cooldown_suppresses_second_outreach():
    clock = FakeClock()
    governor = ProactiveGovernor(GovernanceGate(), clock=clock, min_interval_ms=10_000)
    first = governor.trigger(
        trigger_id="t-1",
        trigger_type="unstated_intent",
        applicant="agent-1",
        evidence_refs=["e"],
        urgency=0.5,
        reach_budget_ref="lease",
    )
    assert first.decision == "sent"
    second = governor.trigger(
        trigger_id="t-2",
        trigger_type="unstated_intent",
        applicant="agent-1",
        evidence_refs=["e"],
        urgency=0.5,
        reach_budget_ref="lease",
    )
    assert second.decision == "suppressed"
    assert second.reason == "cooldown_active"
    clock.advance(10_001)
    third = governor.trigger(
        trigger_id="t-3",
        trigger_type="unstated_intent",
        applicant="agent-1",
        evidence_refs=["e"],
        urgency=0.5,
        reach_budget_ref="lease",
    )
    assert third.decision == "sent"


def test_persona_export_lists_history_without_values(ring):
    persona = PersonaGraph(ring)
    persona.update_with_evidence(
        signal_id="p-1", attribute="a", value="secret-v1", evidence_refs=["e-1"], confidence=0.5, kid="cgk"
    )
    persona.update_with_evidence(
        signal_id="p-2", attribute="a", value="secret-v2", evidence_refs=["e-2"], confidence=0.6, kid="cgk"
    )
    exported = persona.export(redact=True)
    assert exported["redacted"] is True
    assert len(exported["history"]["a"]) == 2
    assert "secret-v1" not in str(exported)
    assert exported["signals"][0]["version"] == 2


def test_global_ledger_address_keeps_strictest_permission():
    ledger = GlobalLedger()
    ledger.ingest([_event("s-1", "k-1")], session_permission="strict", address="qq:u-1")
    ledger.ingest([_event("s-2", "k-2")], session_permission="privacy_only", address="qq:u-1")
    snapshot = ledger.snapshot()
    assert snapshot.per_session_permissions["s-1"] == "strict"
    assert snapshot.per_session_permissions["s-2"] == "privacy_only"
    assert snapshot.per_address_permissions["qq:u-1"] == "privacy_only"


def test_user_facing_skill_cannot_reuse_stale_diversity_check():
    from agh.contracts import BudgetVector  # noqa: F401

    from agh_cgk.leases import UpdateLeaseManager
    from agh_cgk.skills import SkillGraph, SkillRejected

    clock = FakeClock()
    gate = GovernanceGate()
    leases = UpdateLeaseManager(clock)
    graph = SkillGraph(gate, leases)
    graph.candidate(skill_id="s", version="1.0.0", scope="skill", artifact="word " * 50, source_question_id="q")
    ver = graph.verify("s", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=False)
    # Non-user-facing verification still records honest diversity=false; a stale
    # checks dict cannot promote a user-facing candidate.
    assert ver["checks"]["replay"] is True
    assert ver["checks"]["diversity"] is False
    lease = leases.request(
        lease_id="ul-1",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1.0.0",
        max_change={"max_artifacts": 1, "max_diff_lines": 10},
        rollback_point="none",
        approver="human:boss",
        tier="T1",
        ttl_ms=60_000,
    )
    with pytest.raises(SkillRejected):
        graph.promote(
            "s",
            "1.0.0",
            applicant="agent-1",
            lease_id=lease.lease_id,
            tier="T1",
            checks={"replay": True, "contract": True, "diversity": True},
            user_facing=True,
        )
