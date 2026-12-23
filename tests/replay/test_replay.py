"""Replay tests: identical event streams replay to bit-identical state digests."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.replay import reduce_events, state_digest
from agh_cgk.loop import CGKContext, LearningLoop


def _run_once():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    result = loop.run_mock_learning_cycle()
    return ctx, result


def test_same_loop_produces_identical_event_stream_digest():
    ctx1, _ = _run_once()
    ctx2, _ = _run_once()
    state1 = reduce_events(ctx1.store.events)
    state2 = reduce_events(ctx2.store.events)
    assert state_digest(state1) == state_digest(state2)


def test_replay_of_stream_matches_recorded_step_digests():
    ctx, _ = _run_once()
    assert ctx.store.verify() is True
    assert ctx.store.check_recorded_digests() == []


def test_replay_is_deterministic_across_calls():
    ctx, _ = _run_once()
    first = ctx.store.replay().digest
    second = ctx.store.replay().digest
    assert first == second


def test_tampering_with_log_file_is_detected(tmp_path):
    import json

    import pytest

    from agh_cgk.adapters.agh_adapter import LogTampered
    from agh_cgk.events.signing import EventKeyRing, SignatureError
    from agh_cgk.events.store import EventStore, make_event

    ring = EventKeyRing({"cgk": b"secret"})
    path = tmp_path / "run.jsonl"
    store = EventStore(path, ring, "cgk")
    store.append(
        make_event(
            event_type="question.created",
            session_id="s",
            agent_id="a",
            purpose="exploration",
            payload={
                "question_id": "q-1",
                "trigger": "uncertainty",
                "question": "why?",
                "expected_info_gain": 0.5,
                "exploration_budget": {},
            },
            idempotency_key="k-1",
        )
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    entry["payload"]["event"]["payload"]["question"] = "tampered"
    lines[0] = json.dumps(entry, ensure_ascii=False)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises((LogTampered, SignatureError)):
        EventStore(path, ring, "cgk").verify()


def test_replay_rejects_tampered_event_signature(tmp_path):
    import json

    import pytest

    from agh_cgk.adapters.agh_adapter import LogTampered
    from agh_cgk.events.signing import EventKeyRing, SignatureError
    from agh_cgk.events.store import EventStore, make_event

    ring = EventKeyRing({"cgk": b"secret"})
    path = tmp_path / "run.jsonl"
    store = EventStore(path, ring, "cgk")
    store.append(
        make_event(
            event_type="question.created",
            session_id="s",
            agent_id="a",
            purpose="exploration",
            payload={
                "question_id": "q-1",
                "trigger": "uncertainty",
                "question": "why?",
                "expected_info_gain": 0.5,
                "exploration_budget": {},
            },
            idempotency_key="k-1",
        )
    )
    lines = path.read_text(encoding="utf-8").splitlines()
    entry = json.loads(lines[0])
    entry["payload"]["event"]["payload"]["question"] = "tampered"
    entry["payload"]["event"]["provenance"]["signature"] = "0" * 64
    lines[0] = json.dumps(entry, ensure_ascii=False)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    with pytest.raises((SignatureError, LogTampered)):
        EventStore(path, ring, "cgk")
