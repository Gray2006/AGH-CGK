"""P1/P2 store tests: batch append, strict sync flag, schema minor compatibility."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.models import CognitiveEvent
from agh_cgk.events.signing import EventKeyRing
from agh_cgk.events.store import EventStore, make_event


def _event(i: int, **kwargs) -> CognitiveEvent:
    base = {
        "event_type": "question.created",
        "session_id": "s",
        "agent_id": "a",
        "purpose": "exploration",
        "payload": {
            "question_id": f"q-{i}",
            "trigger": "curiosity",
            "question": f"question {i}",
            "expected_info_gain": 0.5,
            "exploration_budget": {},
        },
        "idempotency_key": f"k-{i}",
    }
    base.update(kwargs)
    return make_event(**base)


def test_append_many_equals_sequential_append():
    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk", clock=FakeClock())
    events = [_event(i) for i in range(5)]
    out = store.append_many(events)
    assert len(out) == 5
    assert len(store.events) == 5
    assert store.check_recorded_digests() == []
    assert store.verify() is True


def test_append_many_respects_idempotency():
    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk", clock=FakeClock())
    first = _event(1)
    store.append_many([first, first])
    assert len(store.events) == 1


def test_strict_sync_default_and_toggle():
    ring = EventKeyRing({"cgk": b"secret"})
    default = EventStore(None, ring, "cgk")
    assert default.strict_sync is True
    relaxed = EventStore(None, ring, "cgk", strict_sync=False)
    assert relaxed.strict_sync is False
    relaxed.append(_event(1))
    assert relaxed.verify() is True


def test_make_event_schema_version_override():
    event = _event(1, schema_version="1.1")
    assert event.schema_version == "1.1"
    assert event.purpose == "exploration"


def test_new_minor_event_types_pass_validation():
    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk", clock=FakeClock())
    store.append(
        make_event(
            event_type="tool.called",
            session_id="s",
            agent_id="a",
            purpose="execution",
            payload={
                "tool_name": "t",
                "args_hash": "a",
                "result_hash": "r",
                "lease_id": "lease-1",
                "latency_ms": 1,
                "ok": True,
                "framework": "langgraph",
            },
            idempotency_key="k-tool",
        )
    )
    assert any(e.event_type == "tool.called" for e in store.events)
    assert store.check_recorded_digests() == []
