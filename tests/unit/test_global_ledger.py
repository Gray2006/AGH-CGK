"""Global ledger tests: cross-session causal merge, aggregate violations, coordination token."""

from __future__ import annotations

from agh_cgk.events.models import CognitiveEvent
from agh_cgk.global_ledger import AggregatePolicy, CoordinationToken, GlobalLedger


def _event(
    etype: str, *, session: str = "s-1", agent: str = "a-1", key: str, ts_ms: int, payload: dict | None = None
) -> CognitiveEvent:
    base = {
        "event_id": f"evt-{key}",
        "event_type": etype,
        "schema_version": "1.0",
        "session_id": session,
        "task_id": "t",
        "agent_id": agent,
        "idempotency_key": key,
        "created_at": "2026-01-01T00:00:00+00:00",
        "purpose": "execution",
        "payload": {"ts_ms": ts_ms, **(payload or {})},
    }
    return CognitiveEvent(**base)


def test_aggregate_violation_detected_even_when_each_call_is_compliant():
    gl = GlobalLedger()
    gl.add_policy(AggregatePolicy(policy_id="proactive-cap", metric="proactive.triggered", cap=2, window_ms=60_000))
    events = [
        _event(
            "proactive.triggered",
            session=f"s-{i}",
            key=f"k-{i}",
            ts_ms=i * 1000,
            payload={
                "trigger_id": f"t-{i}",
                "trigger_type": "unstated_intent",
                "evidence_refs": ["e"],
                "urgency": 0.5,
                "reach_budget_ref": "lease-1",
                "tier": "T1",
                "decision": "sent",
            },
        )
        for i in range(3)
    ]
    violations = gl.ingest(events)
    assert violations and violations[0]["metric"] == "proactive.triggered"
    assert violations[0]["value"] == 3
    assert len(violations[0]["session_ids"]) >= 2


def test_aggregate_within_cap_has_no_violation():
    gl = GlobalLedger()
    gl.add_policy(AggregatePolicy(policy_id="proactive-cap", metric="proactive.triggered", cap=5, window_ms=60_000))
    events = [
        _event(
            "proactive.triggered",
            session=f"s-{i}",
            key=f"k-{i}",
            ts_ms=i * 1000,
            payload={
                "trigger_id": f"t-{i}",
                "trigger_type": "unstated_intent",
                "evidence_refs": ["e"],
                "urgency": 0.5,
                "reach_budget_ref": "lease-1",
                "tier": "T1",
                "decision": "sent",
            },
        )
        for i in range(3)
    ]
    assert gl.ingest(events) == []


def test_ingest_is_idempotent_across_sessions():
    gl = GlobalLedger()
    e = _event(
        "question.created",
        key="k-1",
        ts_ms=0,
        payload={
            "question_id": "q-1",
            "trigger": "curiosity",
            "question": "why",
            "expected_info_gain": 0.5,
            "exploration_budget": {},
        },
    )
    gl.ingest([e])
    gl.ingest([e])
    assert gl.snapshot().events_seen == 1


def test_same_address_permission_merges_to_strictest():
    from agh_cgk.global_ledger.ledger import _stricter

    assert _stricter("balanced", "privacy_only") == "privacy_only"
    assert _stricter("balanced", "strict") == "strict"
    assert _stricter("strict", "privacy_only") == "privacy_only"
    assert _stricter("strict", "balanced") == "strict"


def test_coordination_token_requires_human_and_defaults_to_deny():
    gl = GlobalLedger()
    assert gl.authorize(None, "cross_session_write") is False
    import pytest

    with pytest.raises(PermissionError):
        gl.issue_token("tok-1", scopes=("cross_session_write",), issued_by="agent-1", ttl_ms=1000)
    token = gl.issue_token("tok-1", scopes=("cross_session_write",), issued_by="human:boss", ttl_ms=1000)
    assert isinstance(token, CoordinationToken)
    assert gl.authorize("tok-1", "cross_session_write") is True
    assert gl.authorize("tok-1", "other_scope") is False


def test_window_expiry_ends_violation():
    gl = GlobalLedger()
    gl.add_policy(AggregatePolicy(policy_id="p", metric="proactive.triggered", cap=1, window_ms=5000))
    events = [
        _event(
            "proactive.triggered",
            session="s-1",
            key="k-1",
            ts_ms=0,
            payload={
                "trigger_id": "t-1",
                "trigger_type": "unstated_intent",
                "evidence_refs": ["e"],
                "urgency": 0.5,
                "reach_budget_ref": "l",
                "tier": "T1",
                "decision": "sent",
            },
        ),
        _event(
            "proactive.triggered",
            session="s-1",
            key="k-2",
            ts_ms=20_000,
            payload={
                "trigger_id": "t-2",
                "trigger_type": "unstated_intent",
                "evidence_refs": ["e"],
                "urgency": 0.5,
                "reach_budget_ref": "l",
                "tier": "T1",
                "decision": "sent",
            },
        ),
    ]
    assert gl.ingest(events) == []
