"""Tamper tests: event, evidence, memory, persona and reasoning tamper are detected."""

from __future__ import annotations

import pytest
from agh.crypto import KeyRing

from agh_cgk.events.models import CognitiveEvent
from agh_cgk.events.signing import EventKeyRing, SignatureError, sign_event, verify_event
from agh_cgk.memory import MemoryRejected, PersonaGraph, PersonaRejected, VerifiedMemory
from agh_cgk.retrieval import EvidenceLedger, EvidenceRejected, EvidenceSigner


def _event() -> CognitiveEvent:
    return CognitiveEvent(
        event_id="e-1",
        event_type="question.created",
        schema_version="1.0",
        session_id="s",
        agent_id="a",
        idempotency_key="k",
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


def test_tampered_event_payload_is_detected():
    ring = EventKeyRing({"cgk": b"secret"})
    signed = sign_event(_event(), ring, "cgk")
    tampered = signed.model_copy(update={"payload": {**signed.payload, "question": "changed"}})
    with pytest.raises(SignatureError):
        verify_event(tampered, ring)


def test_tampered_event_signature_is_detected():
    ring = EventKeyRing({"cgk": b"secret"})
    signed = sign_event(_event(), ring, "cgk")
    tampered = signed.model_copy(update={"provenance": signed.provenance.model_copy(update={"signature": "0" * 64})})
    with pytest.raises(SignatureError):
        verify_event(tampered, ring)


def test_tampered_evidence_is_detected():
    signer = EvidenceSigner(KeyRing.with_secret("retrieval", b"retrieval-secret"), "retrieval")
    ledger = EvidenceLedger(signer)
    ledger.admit(
        evidence_id="ev-1",
        question_id="q",
        source_uri="mock://1",
        source_type="mock-web",
        content="text",
        claim="claim",
    )
    ledger.get("ev-1").claim_hash = "1" * 64
    with pytest.raises(EvidenceRejected):
        ledger.verify_entry("ev-1")


def test_tampered_memory_is_detected(ring):
    mem = VerifiedMemory(ring)
    mem.write(memory_id="m-1", question_id="q", content="v1", evidence_refs=["ev-1"], kid="cgk")
    mem.get_unverified("m-1").content = "v2"
    with pytest.raises(MemoryRejected):
        mem.verify("m-1")


def test_tampered_persona_is_detected(ring):
    persona = PersonaGraph(ring)
    persona.update_with_evidence(
        signal_id="s-1", attribute="a", value="v", evidence_refs=["ev-1"], confidence=0.5, kid="cgk"
    )
    persona._signals["a"].provenance["signature"] = "0" * 64
    with pytest.raises(PersonaRejected):
        persona.verify("a")


def test_tampered_memory_evidence_refs_are_detected(ring):
    mem = VerifiedMemory(ring)
    mem.write(memory_id="m-1", question_id="q", content="v1", evidence_refs=["ev-1"], kid="cgk")
    mem.get_unverified("m-1").evidence_refs = ["ev-999"]
    with pytest.raises(MemoryRejected):
        mem.verify("m-1")
