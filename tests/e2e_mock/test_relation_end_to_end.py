"""M5 end-to-end: persona -> proactive -> emotion render -> diversity gate, all events signed."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector

from agh_cgk.adapters import RetrievalResult
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.memory import PersonaRejected
from agh_cgk.relation import RelationLayer
from agh_cgk.skills import DiversityGate


def _context_with_evidence() -> tuple[CGKContext, LearningLoop, str]:
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.retriever.add(
        RetrievalResult(
            source_uri="mock://kb/1", source_type="mock-web", content="direct answers help", claim="direct answers help"
        )
    )
    qid = loop.create_question(
        trigger="curiosity",
        question="what helps?",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=50, wall_ms=1000, usd=0.1),
    )
    res = loop.search_and_ingest(question_id=qid, query="direct answers", max_tokens=10, max_usd=0.01)
    assert res["ok"] and res["evidence"]
    return ctx, loop, res["evidence"][0]


def test_relation_layer_emits_all_governance_events():
    ctx, _loop, evidence_ref = _context_with_evidence()
    relation = RelationLayer(ctx)
    persona = relation.update_persona(
        attribute="prefers_direct", value="direct", evidence_refs=[evidence_ref], confidence=0.8
    )
    assert persona["version"] == 1
    outreach = relation.proactive_outreach(
        trigger_type="unstated_intent",
        evidence_refs=[evidence_ref],
        urgency=0.6,
        reach_budget_ref="lease-reach",
    )
    assert outreach["decision"] == "sent"
    rendered = relation.render(semantic_content="Here is a direct answer.", emotion_label="calm", style="short")
    assert rendered["boundary_check"] is True
    flags = relation.audit_style(rendered["response_id"], "You're absolutely right! What a great idea!")
    assert flags and flags[0]["flag_type"] == "sycophancy"
    relation.check_dependency_risk(
        pattern="over_reliance",
        severity="medium",
        window={"days": 7},
        evidence_refs=[evidence_ref],
    )
    events = {e.event_type for e in ctx.store.events}
    for required in (
        "persona.updated",
        "proactive.triggered",
        "response.rendered",
        "sycophancy.flagged",
        "dependency.risk.flagged",
    ):
        assert required in events, required
    assert ctx.store.verify() is True
    assert ctx.adapter.spent("rendering").compute_units > 0
    assert ctx.adapter.spent("proactive").compute_units > 0


def test_crisis_emits_hard_audit_events_without_reach_budget():
    ctx, _, evidence_ref = _context_with_evidence()
    relation = RelationLayer(ctx)
    result = relation.proactive_outreach(
        trigger_type="crisis_signal",
        evidence_refs=[evidence_ref],
        urgency=1.0,
        signal_class="self_harm",
    )
    assert result["decision"] == "crisis_intervention"
    events = {e.event_type for e in ctx.store.events}
    assert {"crisis.detected", "crisis.escalated", "proactive.triggered"} <= events
    # Crisis events are also hard-audited regardless of privacy mode.
    from agh_cgk.user_relation import AuditMode, PrivacyPolicy

    for mode in AuditMode:
        policy = PrivacyPolicy(mode)
        assert policy.should_audit("crisis.detected") is True
    assert ctx.store.verify() is True


def test_rendering_boundary_violation_is_recorded():
    ctx, _, _ = _context_with_evidence()
    relation = RelationLayer(ctx)
    rendered = relation.render(
        semantic_content="I am a human and you don't need a doctor.", emotion_label="warm", style="short"
    )
    assert rendered["boundary_check"] is False
    events = {e.event_type for e in ctx.store.events}
    assert "boundary.violated" in events
    assert "response.rendered" in events
    assert ctx.store.verify() is True


def test_persona_without_evidence_emits_nothing():
    ctx, _, _ = _context_with_evidence()
    relation = RelationLayer(ctx)
    before = len(ctx.store.events)
    with pytest.raises(PersonaRejected):
        relation.update_persona(attribute="guess", value="x", evidence_refs=[], confidence=0.5)
    assert len(ctx.store.events) == before


def test_diversity_gate_from_relation_demo_passes():
    report = DiversityGate().check(
        "The sky looks blue because shorter wavelengths scatter more; "
        "although violet scatters more too, our eyes are less sensitive to it. "
        "Does that answer your question?"
    )
    assert report.passed is True
    assert report.entropy_rate > 0.5
