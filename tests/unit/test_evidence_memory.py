"""Unit tests: evidence signing, tamper detection, memory provenance verification."""

from __future__ import annotations

import pytest
from agh.crypto import KeyRing

from agh_cgk.memory import MemoryRejected, VerifiedMemory
from agh_cgk.retrieval import EvidenceLedger, EvidenceRejected, EvidenceSigner


def _signer() -> EvidenceSigner:
    return EvidenceSigner(KeyRing.with_secret("retrieval", b"retrieval-secret"), "retrieval")


def test_evidence_is_signed_with_agh_envelope_and_verifies():
    signer = _signer()
    ledger = EvidenceLedger(signer)
    ev = ledger.admit(
        evidence_id="e-1",
        question_id="q-1",
        source_uri="mock://kb/1",
        source_type="mock-web",
        content="the sky is blue",
        claim="sky blue",
    )
    assert ev.envelope["provenance"]["payload_sha256"]
    assert ledger.verify_entry("e-1").evidence_id == "e-1"


def test_evidence_with_unknown_source_is_rejected():
    ledger = EvidenceLedger(_signer())
    with pytest.raises(EvidenceRejected):
        ledger.admit(
            evidence_id="e-1",
            question_id="q-1",
            source_uri="",
            source_type="mock-web",
            content="x",
            claim="y",
        )


def test_tampered_evidence_payload_is_detected():
    ledger = EvidenceLedger(_signer())
    ledger.admit(
        evidence_id="e-1",
        question_id="q-1",
        source_uri="mock://kb/1",
        source_type="mock-web",
        content="the sky is blue",
        claim="sky blue",
    )
    ledger.get("e-1").envelope["payload"]["claim_hash"] = "0" * 64
    with pytest.raises(EvidenceRejected):
        ledger.verify_entry("e-1")


def test_evidence_hash_mismatch_is_detected():
    ledger = EvidenceLedger(_signer())
    ledger.admit(
        evidence_id="e-1",
        question_id="q-1",
        source_uri="mock://kb/1",
        source_type="mock-web",
        content="the sky is blue",
        claim="sky blue",
    )
    ledger.get("e-1").content_hash = "f" * 64
    with pytest.raises(EvidenceRejected):
        ledger.verify_entry("e-1")


def test_memory_write_requires_evidence(ring):
    mem = VerifiedMemory(ring)
    with pytest.raises(MemoryRejected):
        mem.write(memory_id="m-1", question_id="q-1", content="x", evidence_refs=[], kid="cgk")


def test_memory_verify_and_tamper_detection(ring):
    mem = VerifiedMemory(ring)
    mem.write(memory_id="m-1", question_id="q-1", content="remember this", evidence_refs=["e-1"], kid="cgk")
    assert mem.retrieve_verified("m-1").content == "remember this"
    mem.get_unverified("m-1").content = "tampered"
    with pytest.raises(MemoryRejected):
        mem.retrieve_verified("m-1")


def test_memory_signature_tamper_detected(ring):
    mem = VerifiedMemory(ring)
    mem.write(memory_id="m-1", question_id="q-1", content="remember this", evidence_refs=["e-1"], kid="cgk")
    mem.get_unverified("m-1").provenance["signature"] = "0" * 64
    with pytest.raises(MemoryRejected):
        mem.verify("m-1")


def test_memory_delete_and_history(ring):
    mem = VerifiedMemory(ring)
    mem.write(memory_id="m-1", question_id="q-1", content="v1", evidence_refs=["e-1"], kid="cgk")
    mem.write(memory_id="m-1", question_id="q-1", content="v2", evidence_refs=["e-1"], kid="cgk")
    assert len(mem.history("m-1")) == 2
    assert mem.delete("m-1") is True
    with pytest.raises(MemoryRejected):
        mem.verify("m-1")


def test_redacted_export_has_no_content(ring):
    mem = VerifiedMemory(ring)
    mem.write(memory_id="m-1", question_id="q-1", content="sensitive text", evidence_refs=["e-1"], kid="cgk")
    exported = mem.export(redact=True)
    assert "content" not in exported[0]
    assert "sensitive text" not in str(exported)
    assert "content" in mem.export(redact=False)[0]
