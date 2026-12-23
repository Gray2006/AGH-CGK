"""End-to-end mock: full learning loop + relation layer, zero real tokens."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector

from agh_cgk.adapters import MockQQ, QQMessage, RetrievalResult
from agh_cgk.distill import TeacherPoolCompiler
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.user_relation import AuditMode, EmotionRenderer, PrivacyPolicy, ProactiveGovernor


def test_full_learning_loop_is_replayable_and_complete():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    result = loop.run_mock_learning_cycle()
    assert result["ok"] is True
    assert result["promoted"]["promoted"] is True
    assert result["rolled_back"]["to_version"] == "1.0.0"
    assert result["new_question_id"].startswith("q-")
    event_types = {e.event_type for e in ctx.store.events}
    for required in (
        "question.created",
        "question.closed",
        "search.reserved",
        "search.completed",
        "evidence.signed",
        "memory.written",
        "memory.retrieved",
        "hypothesis.proposed",
        "hypothesis.arbitrated",
        "reasoning.step",
        "skill.candidate",
        "skill.verified",
        "update_lease.granted",
        "update_lease.settled",
        "skill.promoted",
        "skill.rolled_back",
    ):
        assert required in event_types, required
    assert ctx.store.verify() is True
    assert ctx.store.check_recorded_digests() == []
    assert ctx.adapter.spent("exploration").compute_units > 0
    for purpose in ("exploration", "execution", "update"):
        assert ctx.adapter.spent(purpose).le(ctx.adapter.cap_vector(purpose))


def test_no_external_retrieval_happens_without_reservation():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    qid = loop.create_question(
        trigger="curiosity",
        question="q",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=50, wall_ms=1000, usd=0.1),
    )
    loop.search_and_ingest(question_id=qid, query="q", max_tokens=10, max_usd=0.01)
    reserved = [e for e in ctx.store.events if e.event_type == "search.reserved"]
    assert len(reserved) == 1
    assert ctx.store.events.index(reserved[0]) < max(
        i for i, e in enumerate(ctx.store.events) if e.event_type == "search.completed"
    )


def test_polluted_evidence_is_rejected_not_ingested():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.retriever.add(
        RetrievalResult(
            source_uri="mock://polluted",
            source_type="mock-web",
            content="sky",
            claim="sky",
            license="unknown",
            polluted=True,
        )
    )
    qid = loop.create_question(
        trigger="curiosity",
        question="sky?",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=50, wall_ms=1000, usd=0.1),
    )
    result = loop.search_and_ingest(question_id=qid, query="sky", max_tokens=10, max_usd=0.01)
    assert result["rejected"] == 1
    assert result["evidence"] == []


def test_budget_exhaustion_halts_without_auto_top_up():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    qid = loop.create_question(
        trigger="curiosity",
        question="q",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=1000, wall_ms=1000, usd=1.0),
    )
    first = loop.search_and_ingest(question_id=qid, query="q", max_tokens=10, max_usd=0.01)
    assert first["ok"] is True
    for _ in range(400):
        res = loop.search_and_ingest(question_id=qid, query="q", max_tokens=10, max_usd=0.01)
        if not res["ok"]:
            break
    else:
        raise AssertionError("exploration cap never triggered")
    assert any(e.event_type == "budget.exceeded" for e in ctx.store.events)
    assert ctx.adapter.ledger.budget.compute_units == 1000
    assert ctx.adapter.cap_share("exploration") == 0.15


def test_relation_layer_events_are_signed_and_auditable():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.retriever.add(
        RetrievalResult(source_uri="mock://kb/1", source_type="mock-web", content="q evidence", claim="q claim")
    )
    qid = loop.create_question(
        trigger="curiosity",
        question="q",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=50, wall_ms=1000, usd=0.1),
    )
    res = loop.search_and_ingest(question_id=qid, query="q", max_tokens=10, max_usd=0.01)
    evidence_ref = res["evidence"][0]
    signal = ctx.persona.update_with_evidence(
        signal_id="p-1",
        attribute="likes_direct",
        value="direct",
        evidence_refs=[evidence_ref],
        confidence=0.8,
        kid="cgk",
    )
    loop._emit(
        "persona.updated",
        {
            "signal_id": signal.signal_id,
            "attribute": signal.attribute,
            "value_hash": signal.value_hash,
            "evidence_refs": list(signal.evidence_refs),
            "provenance": {k: v for k, v in signal.provenance.items() if k in ("signer", "signature")},
            "confidence": signal.confidence,
            "user_visible": signal.user_visible,
            "version": signal.version,
        },
        purpose="execution",
    )
    governor = ProactiveGovernor(ctx.governance)
    decision = governor.trigger(
        trigger_id="t-1",
        trigger_type="unstated_intent",
        applicant="cgk-agent",
        evidence_refs=[evidence_ref],
        urgency=0.6,
        reach_budget_ref="lease-reach",
    )
    assert decision.decision == "sent"
    loop._emit(
        "proactive.triggered",
        ProactiveGovernor.payload(
            decision, trigger_type="unstated_intent", urgency=0.6, reach_budget_ref="lease-reach", content_hash="abc"
        ),
        purpose="proactive",
    )
    lease = ctx.adapter.reserve(
        purpose="rendering",
        principal="cgk/agent",
        operation="render",
        estimate=BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
        max_tokens=16,
        idempotency_key="render-1",
        session_id=ctx.session_id,
    )
    renderer = EmotionRenderer()
    rendered = renderer.render(
        semantic_content="Here is a direct answer with care.",
        emotion_label="calm",
        style="short",
        lease_id=lease.public_id,
        response_id="r-1",
    )
    ctx.adapter.settle(
        lease,
        BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
        idempotency_key="render-1",
        session_id=ctx.session_id,
    )
    loop._emit("response.rendered", rendered.to_event_payload(), purpose="rendering")
    assert {e.event_type for e in ctx.store.events} >= {"persona.updated", "proactive.triggered", "response.rendered"}
    assert ctx.store.verify() is True


def test_qq_adapter_is_private_text_only_and_cannot_self_trigger():
    qq = MockQQ()
    assert qq.receive(QQMessage(message_id="m-1", chat_type="group", sender_id="u", text="hi")) is False
    assert qq.receive(QQMessage(message_id="m-2", chat_type="private", sender_id="u", text="hi")) is True
    with pytest.raises(PermissionError):
        qq.send(message_id="m-3", sender_id="u", text="proactive ping", proactive=True)
    msg = qq.send(message_id="m-4", sender_id="u", text="reply", reply_to="m-2")
    assert msg.chat_type == "private" and msg.reply_to == "m-2"


def test_distillation_requires_verified_teachers_and_adapter_lease():
    ctx = CGKContext(clock=FakeClock())
    compiler = TeacherPoolCompiler(ctx.leases, ctx.skills)
    with pytest.raises(ValueError):
        compiler.compile_teacher_pool(
            plan_id="d-1",
            teachers=[{"skill_id": "s", "verified": False}],
            dataset=["d"],
            student_version="2.0",
            lease_id="ul",
            applicant="agent-1",
        )
    lease = ctx.leases.request(
        lease_id="ul-distill",
        agent_id="cgk-agent",
        scope="adapter",
        candidate_ref="student:2.0",
        max_change={"max_artifacts": 1, "max_diff_lines": 10},
        rollback_point="student:1.0",
        approver="human:boss",
        tier="T1",
        ttl_ms=60_000,
    )
    plan = compiler.compile_teacher_pool(
        plan_id="d-1",
        teachers=[
            {
                "skill_id": "skill:1",
                "version": "1.0.0",
                "artifact_hash": "h",
                "provenance": {"signer": "s", "signature": "x"},
                "verified": True,
            }
        ],
        dataset=["sample 1"],
        student_version="2.0",
        lease_id=lease.lease_id,
        applicant="cgk-agent",
    )
    assert len(plan.dataset_hash) == 64
    assert plan.teachers[0]["provenance"]


def test_privacy_defaults_redact_and_audit_ai_only():
    policy = PrivacyPolicy(AuditMode.BALANCED)
    assert policy.should_audit("skill.promoted") is True
    assert policy.should_audit("emotion.expression") is False
    exported = policy.export_redaction({"text": "private", "response": "secret"})
    assert exported["text"] == "[REDACTED]" and exported["response"] == "[REDACTED]"
