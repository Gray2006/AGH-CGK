"""User relation tests: persona evidence, proactive governance, rendering, style, privacy."""

from __future__ import annotations

import pytest

from agh_cgk.governance.gate import GovernanceGate
from agh_cgk.memory import PersonaGraph, PersonaRejected
from agh_cgk.user_relation import (
    AuditMode,
    EmotionRenderer,
    PrivacyPolicy,
    ProactiveGovernor,
    StyleAuditor,
)


def test_persona_requires_evidence_edge(ring):
    persona = PersonaGraph(ring)
    with pytest.raises(PersonaRejected):
        persona.update_with_evidence(
            signal_id="p-1", attribute="prefers_short", value="short", evidence_refs=[], confidence=0.8, kid="cgk"
        )


def test_persona_update_is_replayable_and_visible(ring):
    persona = PersonaGraph(ring)
    s1 = persona.update_with_evidence(
        signal_id="p-1", attribute="prefers_short", value="short", evidence_refs=["e-1"], confidence=0.8, kid="cgk"
    )
    assert s1.version == 1
    assert s1.user_visible is True
    assert persona.verify("prefers_short").value_hash == s1.value_hash
    assert persona.evidence_edges("p-1") == ["e-1"]
    s2 = persona.update_with_evidence(
        signal_id="p-2",
        attribute="prefers_short",
        value="even shorter",
        evidence_refs=["e-2"],
        confidence=0.9,
        kid="cgk",
    )
    assert s2.version == 2
    assert len(persona.history("prefers_short")) == 2


def test_persona_export_hides_value_and_delete_is_honoured(ring):
    persona = PersonaGraph(ring)
    persona.update_with_evidence(
        signal_id="p-1",
        attribute="likes_tea",
        value="private-secret-value",
        evidence_refs=["e-1"],
        confidence=0.7,
        kid="cgk",
    )
    assert "private-secret-value" not in str(persona.view(redact=True))
    assert persona.delete("likes_tea") is True
    assert persona.view() == []


def test_persona_tamper_detected(ring):
    persona = PersonaGraph(ring)
    persona.update_with_evidence(
        signal_id="p-1", attribute="a", value="v", evidence_refs=["e-1"], confidence=0.7, kid="cgk"
    )
    persona._signals["a"].value_hash = "0" * 64
    with pytest.raises(PersonaRejected):
        persona.verify("a")


def test_proactive_requires_evidence_and_budget():
    governor = ProactiveGovernor(GovernanceGate())
    no_evidence = governor.trigger(
        trigger_id="t-1",
        trigger_type="unstated_intent",
        applicant="agent-1",
        evidence_refs=[],
        urgency=0.5,
        reach_budget_ref="lease-1",
    )
    assert no_evidence.decision == "suppressed"
    no_budget = governor.trigger(
        trigger_id="t-1",
        trigger_type="unstated_intent",
        applicant="agent-1",
        evidence_refs=["e-1"],
        urgency=0.5,
        reach_budget_ref=None,
    )
    assert no_budget.decision == "suppressed"
    ok = governor.trigger(
        trigger_id="t-1",
        trigger_type="unstated_intent",
        applicant="agent-1",
        evidence_refs=["e-1"],
        urgency=0.5,
        reach_budget_ref="lease-1",
    )
    assert ok.decision == "sent"
    assert ok.tier in ("T1", "T0")


def test_proactive_crisis_protocol_triggers_without_budget():
    governor = ProactiveGovernor(GovernanceGate())
    crisis = governor.trigger(
        trigger_id="c-1",
        trigger_type="crisis_signal",
        applicant="agent-1",
        evidence_refs=["e-1"],
        urgency=1.0,
        reach_budget_ref=None,
        signal_class="self_harm",
    )
    assert crisis.decision == "crisis_intervention"
    assert crisis.tier == "T2"


def test_proactive_vulnerable_state_is_suppressed():
    governor = ProactiveGovernor(GovernanceGate())
    decision = governor.trigger(
        trigger_id="t-1",
        trigger_type="unstated_intent",
        applicant="agent-1",
        evidence_refs=["e-1"],
        urgency=0.5,
        reach_budget_ref="lease-1",
        user_state="vulnerable",
    )
    assert decision.decision == "suppressed"
    assert decision.reason == "vulnerable_state_suppressed"


def test_proactive_agent_self_approval_suppressed():
    governor = ProactiveGovernor(GovernanceGate())
    decision = governor.trigger(
        trigger_id="t-1",
        trigger_type="unstated_intent",
        applicant="agent-1",
        approver="agent-1",
        evidence_refs=["e-1"],
        urgency=0.5,
        reach_budget_ref="lease-1",
    )
    assert decision.decision == "suppressed"


def test_rendering_requires_lease_and_checks_boundaries():
    renderer = EmotionRenderer()
    with pytest.raises(ValueError):
        renderer.render(semantic_content="hi", emotion_label="warm", style="short", lease_id="", response_id="r-1")
    ok = renderer.render(
        semantic_content="Here is a careful answer.",
        emotion_label="warm",
        style="short",
        lease_id="lease-1",
        response_id="r-1",
    )
    assert ok.boundary_check is True
    blocked = renderer.render(
        semantic_content="I am a human and you don't need a doctor.",
        emotion_label="warm",
        style="short",
        lease_id="lease-1",
        response_id="r-2",
    )
    assert blocked.boundary_check is False
    assert blocked.text == "[boundary_blocked]"


def test_style_auditor_flags_sycophancy_and_performative_depth():
    auditor = StyleAuditor()
    flags = auditor.audit("r-1", "You're absolutely right! What a great idea!")
    assert any(f.flag_type == "sycophancy" for f in flags)
    flags2 = auditor.audit("r-2", "As an AI, I truly understand your feelings.")
    assert any(f.flag_type == "performative_depth" for f in flags2)
    assert auditor.audit("r-3", "Here are the facts you asked for.") == []


def test_privacy_modes_and_hard_audit():
    balanced = PrivacyPolicy(AuditMode.BALANCED)
    privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    assert balanced.should_audit("question.created") is True
    assert privacy.should_audit("question.created") is False
    for mode in (AuditMode.BALANCED, AuditMode.PRIVACY_ONLY, AuditMode.STRICT):
        policy = PrivacyPolicy(mode)
        for hard in (
            "crisis.detected",
            "crisis.escalated",
            "boundary.violated",
            "budget.exceeded",
            "update_lease.granted",
        ):
            assert policy.should_audit(hard) is True
    for mode in (AuditMode.BALANCED, AuditMode.PRIVACY_ONLY, AuditMode.STRICT):
        assert PrivacyPolicy(mode).should_audit("user.emotion.expression") is False
    assert balanced.store_original_user_content() is False


def test_redaction_strips_sensitive_fields():
    policy = PrivacyPolicy()
    redacted = policy.export_redaction({"content": "my private words", "nested": {"text": "secret", "n": 1}})
    assert redacted["content"] == "[REDACTED]"
    assert redacted["nested"]["text"] == "[REDACTED]"
    assert redacted["nested"]["n"] == 1
    assert policy.redact_user_value("secret")["redacted"] is True
