"""Key rotation: old events stay verifiable, new events use the new kid."""

from __future__ import annotations

import pytest

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.signing import EventKeyRing, SignatureError
from agh_cgk.events.store import EventStore, make_event


def _event(i: int):
    return make_event(
        event_type="question.created",
        session_id="s",
        agent_id="a",
        purpose="exploration",
        payload={
            "question_id": f"q-{i}",
            "trigger": "curiosity",
            "question": "why",
            "expected_info_gain": 0.5,
            "exploration_budget": {},
        },
        idempotency_key=f"k-{i}",
    )


def test_rotate_signing_key_keeps_old_events_verifiable():
    ring = EventKeyRing({"cgk-1": b"secret-1"})
    store = EventStore(None, ring, "cgk-1", clock=FakeClock())
    first = store.append(_event(1))
    assert first.provenance.signer == "hmac-sha256:cgk-1"
    ring.add_key("cgk-2", b"secret-2")
    store.rotate_signing_key("cgk-2")
    second = store.append(_event(2))
    assert second.provenance.signer == "hmac-sha256:cgk-2"
    assert store.verify() is True
    assert all(e.provenance.signer in ("hmac-sha256:cgk-1", "hmac-sha256:cgk-2") for e in store.events)


def test_rotate_to_unknown_key_is_rejected():
    ring = EventKeyRing({"cgk-1": b"secret-1"})
    store = EventStore(None, ring, "cgk-1", clock=FakeClock())
    with pytest.raises(SignatureError):
        store.rotate_signing_key("nope")


def test_old_events_fail_if_old_key_removed_from_ring():
    ring = EventKeyRing({"cgk-1": b"secret-1"})
    store = EventStore(None, ring, "cgk-1", clock=FakeClock())
    store.append(_event(1))
    ring._keys.pop("cgk-1")
    with pytest.raises(SignatureError):
        store.verify()
