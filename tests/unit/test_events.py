"""Unit tests: event envelope, signing, idempotency, TTL and question state machine."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector
from pydantic import ValidationError

from agh_cgk.events.models import CognitiveEvent


def _event(**overrides):
    base = {
        "event_id": "evt-1",
        "event_type": "question.created",
        "schema_version": "1.0",
        "session_id": "sess-1",
        "task_id": "task-1",
        "agent_id": "agent-1",
        "idempotency_key": "k-1",
        "created_at": "2026-01-01T00:00:00+00:00",
        "purpose": "exploration",
        "payload": {
            "question_id": "q-1",
            "trigger": "uncertainty",
            "question": "why?",
            "expected_info_gain": 0.5,
            "exploration_budget": {"compute_units": 1, "wall_ms": 10, "usd": 0.01},
        },
        "provenance": {"signer": "hmac-sha256:cgk", "signature": "sig", "source_hash": "hash"},
    }
    base.update(overrides)
    return CognitiveEvent(**base)


def test_event_envelope_fields_and_purpose_validation():
    event = _event()
    assert event.event_type == "question.created"
    assert event.purpose == "exploration"
    assert event.schema_version == "1.0"
    with pytest.raises(ValidationError):
        _event(purpose="not-a-purpose")


def test_unknown_major_schema_is_rejected():
    with pytest.raises(ValidationError):
        _event(schema_version="2.0")


def test_future_minor_and_extra_fields_are_accepted():
    event = CognitiveEvent(**{**_event().model_dump(), "future_field": {"x": 1}, "schema_version": "1.7"})
    assert event.schema_version == "1.7"
    assert event.future_field == {"x": 1}


def test_question_state_machine_transitions():
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.questions import InvalidTransition, QuestionLedger

    ql = QuestionLedger(clock=FakeClock())
    q = ql.create(
        question_id="q-1",
        trigger="curiosity",
        question="why is the sky blue?",
        expected_info_gain=0.7,
        exploration_budget=BudgetVector(compute_units=10, wall_ms=100, usd=0.1),
    )
    assert q.state.value == "open"
    ql.start_search("q-1", "s-1")
    assert ql.get("q-1").state.value == "searching"
    ql.add_evidence("q-1", "e-1")
    ql.propose_hypothesis("q-1", "h-1")
    assert ql.get("q-1").state.value == "hypothesis"
    ql.close("q-1", resolution="answered", summary="done")
    assert ql.get("q-1").state.value == "closed"
    with pytest.raises(InvalidTransition):
        ql.close("q-1", resolution="answered", summary="again")


def test_question_cannot_close_answered_without_evidence():
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.questions import InvalidTransition, QuestionLedger

    ql = QuestionLedger(clock=FakeClock())
    ql.create(
        question_id="q-1",
        trigger="flag",
        question="why?",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=10, wall_ms=100, usd=0.1),
    )
    with pytest.raises(InvalidTransition):
        ql.close("q-1", resolution="answered", summary="no evidence")
    ql.close("q-1", resolution="abandoned", summary="gave up")
    assert ql.get("q-1").state.value == "abandoned"


def test_question_exploration_budget_is_enforced():
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.questions import QuestionLedger

    ql = QuestionLedger(clock=FakeClock())
    ql.create(
        question_id="q-1",
        trigger="curiosity",
        question="why?",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=5, wall_ms=100, usd=0.1),
    )
    ql.charge_exploration("q-1", BudgetVector(compute_units=4, wall_ms=10, usd=0.05))
    with pytest.raises(PermissionError):
        ql.charge_exploration("q-1", BudgetVector(compute_units=2, wall_ms=10, usd=0.01))


def test_idempotency_key_returns_same_event():
    from agh_cgk.events.signing import EventKeyRing
    from agh_cgk.events.store import EventStore, make_event

    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk")
    payload = {
        "question_id": "q-1",
        "trigger": "uncertainty",
        "question": "why?",
        "expected_info_gain": 0.5,
        "exploration_budget": {"compute_units": 1, "wall_ms": 10, "usd": 0.01},
    }
    first = store.append(
        make_event(
            event_type="question.created",
            session_id="s",
            agent_id="a",
            purpose="exploration",
            payload=payload,
            idempotency_key="k-1",
        )
    )
    second = store.append(
        make_event(
            event_type="question.created",
            session_id="s",
            agent_id="a",
            purpose="exploration",
            payload=payload,
            idempotency_key="k-1",
        )
    )
    assert first.event_id == second.event_id
    assert len(store.events) == 1


def test_idempotency_key_conflict_is_rejected():
    from agh_cgk.events.signing import EventKeyRing
    from agh_cgk.events.store import EventStore, IdempotencyConflict, make_event

    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk")
    p1 = {
        "question_id": "q-1",
        "trigger": "uncertainty",
        "question": "a",
        "expected_info_gain": 0.5,
        "exploration_budget": {},
    }
    p2 = {**p1, "question": "b"}
    store.append(
        make_event(
            event_type="question.created",
            session_id="s",
            agent_id="a",
            purpose="exploration",
            payload=p1,
            idempotency_key="k-1",
        )
    )
    with pytest.raises(IdempotencyConflict):
        store.append(
            make_event(
                event_type="question.created",
                session_id="s",
                agent_id="a",
                purpose="exploration",
                payload=p2,
                idempotency_key="k-1",
            )
        )


def test_unknown_event_is_rejected_or_degraded():
    from agh_cgk.events.signing import EventKeyRing
    from agh_cgk.events.store import EventStore, UnknownEventError, make_event

    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk")
    with pytest.raises(UnknownEventError):
        store.append(
            make_event(
                event_type="unknown.event",
                session_id="s",
                agent_id="a",
                purpose="execution",
                payload={},
                idempotency_key="k",
            )
        )
    lenient = EventStore(None, ring, "cgk", allow_unknown=True)
    lenient.append(
        make_event(
            event_type="unknown.event",
            session_id="s",
            agent_id="a",
            purpose="execution",
            payload={},
            idempotency_key="k",
        )
    )
    assert len(lenient.degraded) == 1


def test_missing_payload_field_is_rejected():
    from agh_cgk.events.schema import MissingPayloadField
    from agh_cgk.events.signing import EventKeyRing
    from agh_cgk.events.store import EventStore, make_event

    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk")
    with pytest.raises(MissingPayloadField):
        store.append(
            make_event(
                event_type="question.created",
                session_id="s",
                agent_id="a",
                purpose="exploration",
                payload={"question_id": "q"},
                idempotency_key="k",
            )
        )


def test_event_signature_detects_tamper():
    from agh_cgk.events.signing import EventKeyRing, SignatureError, sign_event, verify_event

    ring = EventKeyRing({"cgk": b"secret"})
    event = _event(
        provenance=None,
        payload={
            "question_id": "q-1",
            "trigger": "uncertainty",
            "question": "why?",
            "expected_info_gain": 0.5,
            "exploration_budget": {},
        },
    )
    signed = sign_event(event, ring, "cgk")
    verify_event(signed, ring)
    tampered = signed.model_copy(update={"payload": {**signed.payload, "question": "changed"}})
    with pytest.raises(SignatureError):
        verify_event(tampered, ring)
