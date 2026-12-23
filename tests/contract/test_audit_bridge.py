"""Audit bridge: cognitive events mirrored into AGH AuditSession, verifiable and redactable."""

from __future__ import annotations

from agh_cgk.audit_bridge import AuditBridge
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop


def test_audit_session_verifies_and_replays_mirrored_events(tmp_path):
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.run_mock_learning_cycle()
    bridge = AuditBridge(tmp_path / "audit.jsonl")
    count = bridge.record_many(ctx.store.events)
    bridge.close()
    assert count == len(ctx.store.events)
    assert bridge.verify() is True
    summary = bridge.replay()
    assert summary["entries"] >= count
    assert summary["head"]


def test_audit_bridge_redacted_export_has_no_user_text(tmp_path):
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.run_mock_learning_cycle()
    bridge = AuditBridge(tmp_path / "audit.jsonl")
    bridge.record_many(ctx.store.events)
    out = bridge.export(tmp_path / "bundle.json", redact=True)
    text = out.read_text(encoding="utf-8")
    assert "Why is the sky blue" not in text
    assert "Rayleigh scattering" not in text


def test_audit_bridge_store_payload_false_keeps_hashes_only(tmp_path):
    from agh_cgk.events.signing import EventKeyRing
    from agh_cgk.events.store import EventStore, make_event

    ring = EventKeyRing({"cgk": b"secret"})
    store = EventStore(None, ring, "cgk")
    event = store.append(
        make_event(
            event_type="question.created",
            session_id="s",
            agent_id="a",
            purpose="exploration",
            payload={
                "question_id": "q",
                "trigger": "curiosity",
                "question": "secret question text",
                "expected_info_gain": 0.5,
                "exploration_budget": {},
            },
            idempotency_key="k",
        )
    )
    bridge = AuditBridge(tmp_path / "audit.jsonl", store_payload=False)
    bridge.record(event)
    bridge.close()
    raw = (tmp_path / "audit.jsonl").read_text(encoding="utf-8")
    assert "secret question text" not in raw
    assert bridge.verify() is True
