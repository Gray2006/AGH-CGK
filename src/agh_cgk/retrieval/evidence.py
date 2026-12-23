"""Signed evidence entries. Uses AGH ProvenanceGateway/EnvelopeVerifier for provenance."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import (
    EnvelopeVerifier,
    KeyRing,
    ProvenanceError,
    ProvenanceGateway,
    SignedEnvelope,
    TrustLevel,
    sha256_hex,
)


class EvidenceRejected(Exception):
    def __init__(self, evidence_id: str, reason: str) -> None:
        super().__init__(f"evidence {evidence_id} rejected: {reason}")
        self.evidence_id = evidence_id
        self.reason = reason


@dataclass
class Evidence:
    evidence_id: str
    question_id: str
    source_uri: str
    source_type: str
    content_hash: str
    claim_hash: str
    trust: int
    counter_evidence: bool
    envelope: dict[str, Any]
    license: str = "unknown"
    weight: float = 1.0

    def to_event_payload(self) -> dict[str, Any]:
        return {
            "evidence_id": self.evidence_id,
            "question_id": self.question_id,
            "source_uri": self.source_uri,
            "source_type": self.source_type,
            "content_hash": self.content_hash,
            "claim_hash": self.claim_hash,
            "trust": self.trust,
            "counter_evidence": self.counter_evidence,
            "envelope": self.envelope,
        }


@dataclass
class EvidenceSigner:
    """Consumer-side wrapper over AGH ProvenanceGateway and EnvelopeVerifier."""

    keyring: KeyRing
    kid: str
    gateway: ProvenanceGateway = field(init=False)
    verifier: EnvelopeVerifier = field(init=False)

    def __post_init__(self) -> None:
        self.gateway = ProvenanceGateway(self.keyring, self.kid)

    def sign_claim(
        self,
        *,
        evidence_id: str,
        content: str,
        claim: str,
        source_uri: str,
        source_type: str,
    ) -> dict[str, Any]:
        payload = {
            "evidence_id": evidence_id,
            "source_uri": source_uri,
            "source_type": source_type,
            "content_hash": sha256_hex({"content": content}),
            "claim_hash": sha256_hex({"claim": claim}),
        }
        envelope: SignedEnvelope = self.gateway.issue(
            payload=payload,
            producer_id="cgk/retrieval",
            producer_kind="gateway",
            parent_contract_id=None,
            trust=TrustLevel.LOCAL,
            event_id=evidence_id,
        )
        return envelope.model_dump(mode="json")

    def verify(self, envelope: dict[str, Any]) -> Any:
        """Stateless signature/payload verification for stored evidence.

        Re-verifying a stored envelope must be idempotent, so each check uses a
        fresh AGH EnvelopeVerifier; replay of an evidence_id is blocked at the
        EvidenceLedger level instead.
        """
        try:
            parsed = SignedEnvelope.model_validate(envelope)
            return EnvelopeVerifier(self.keyring).verify(parsed)
        except ProvenanceError as exc:
            raise EvidenceRejected("unknown", exc.code) from exc
        except Exception as exc:  # schema validation failures
            raise EvidenceRejected("unknown", f"invalid_envelope:{exc}") from exc

    def verify_claim(self, envelope: dict[str, Any], content: str, claim: str) -> None:
        prov = self.verify(envelope)
        payload = SignedEnvelope.model_validate(envelope).payload
        if payload.get("content_hash") != sha256_hex({"content": content}):
            raise EvidenceRejected(prov.event_id, "content_hash_mismatch")
        if payload.get("claim_hash") != sha256_hex({"claim": claim}):
            raise EvidenceRejected(prov.event_id, "claim_hash_mismatch")


@dataclass
class EvidenceLedger:
    signer: EvidenceSigner
    _items: dict[str, Evidence] = field(default_factory=dict, init=False, repr=False)

    def admit(
        self,
        *,
        evidence_id: str,
        question_id: str,
        source_uri: str,
        source_type: str,
        content: str,
        claim: str,
        counter_evidence: bool = False,
        trust: int = int(TrustLevel.LOCAL),
        license: str = "unknown",
        pre_signed: dict[str, Any] | None = None,
    ) -> Evidence:
        if evidence_id in self._items:
            raise EvidenceRejected(evidence_id, "duplicate_evidence_id")
        envelope = pre_signed or self.signer.sign_claim(
            evidence_id=evidence_id,
            content=content,
            claim=claim,
            source_uri=source_uri,
            source_type=source_type,
        )
        self.signer.verify_claim(envelope, content, claim)
        if source_uri.strip() == "" or source_type.strip() == "":
            raise EvidenceRejected(evidence_id, "unknown_source")
        ev = Evidence(
            evidence_id=evidence_id,
            question_id=question_id,
            source_uri=source_uri,
            source_type=source_type,
            content_hash=sha256_hex({"content": content}),
            claim_hash=sha256_hex({"claim": claim}),
            trust=int(trust),
            counter_evidence=counter_evidence,
            envelope=envelope,
            license=license,
        )
        self._items[evidence_id] = ev
        return ev

    def get(self, evidence_id: str) -> Evidence:
        return self._items[evidence_id]

    def verify_entry(self, evidence_id: str) -> Evidence:
        """Re-verify an evidence entry from its stored envelope; tamper is rejected."""
        ev = self._items[evidence_id]
        try:
            prov = self.signer.verify(ev.envelope)
        except EvidenceRejected as exc:
            raise EvidenceRejected(evidence_id, exc.reason) from exc
        payload = SignedEnvelope.model_validate(ev.envelope).payload
        if payload.get("content_hash") != ev.content_hash:
            raise EvidenceRejected(evidence_id, "content_hash_mismatch")
        if payload.get("claim_hash") != ev.claim_hash:
            raise EvidenceRejected(evidence_id, "claim_hash_mismatch")
        if prov.event_id != ev.evidence_id:
            raise EvidenceRejected(evidence_id, "evidence_id_mismatch")
        return ev

    def all(self) -> list[Evidence]:
        return list(self._items.values())

    def counter_evidence(self, question_id: str | None = None) -> list[Evidence]:
        return [
            e
            for e in self._items.values()
            if e.counter_evidence and (question_id is None or e.question_id == question_id)
        ]
