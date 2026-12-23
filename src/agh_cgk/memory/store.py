"""Provenance-bearing memory; verification on read; tamper is rejected."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import ProvenanceError, sha256_hex


class MemoryRejected(Exception):
    def __init__(self, memory_id: str, reason: str) -> None:
        super().__init__(f"memory {memory_id} rejected: {reason}")
        self.memory_id = memory_id
        self.reason = reason


def memory_id_hash(memory_id: str) -> str:
    return sha256_hex({"memory_id": memory_id})


@dataclass
class MemoryEntry:
    memory_id: str
    question_id: str
    content_hash: str
    provenance: dict[str, Any]
    evidence_refs: list[str]
    version: int = 1
    content: str = ""
    deleted: bool = False


@dataclass
class VerifiedMemory:
    """Memory store that verifies producer signatures and content hashes on read."""

    ring: Any
    _entries: dict[str, MemoryEntry] = field(default_factory=dict, init=False, repr=False)
    _versions: dict[str, list[MemoryEntry]] = field(default_factory=dict, init=False, repr=False)

    def _sign_text(self, memory_id: str, question_id: str, content_hash: str, evidence_refs: list[str]) -> str:
        from ..adapters.agh_adapter import canonical_bytes

        return canonical_bytes(
            {
                "memory_id": memory_id,
                "question_id": question_id,
                "content_hash": content_hash,
                "evidence_refs": evidence_refs,
            }
        ).decode("utf-8")

    def make_provenance(
        self, *, memory_id: str, question_id: str, content: str, evidence_refs: list[str], kid: str
    ) -> dict[str, Any]:
        content_hash = sha256_hex({"content": content})
        text = self._sign_text(memory_id, question_id, content_hash, evidence_refs)
        signature = self.ring.sign_text(kid, text)
        return {
            "signer": self.ring.label(kid),
            "signature": signature,
            "content_hash": content_hash,
            "evidence_refs": list(evidence_refs),
        }

    def write(
        self,
        *,
        memory_id: str,
        question_id: str,
        content: str,
        evidence_refs: list[str],
        kid: str,
        evidence_verifier: Any | None = None,
    ) -> MemoryEntry:
        if not evidence_refs:
            raise MemoryRejected(memory_id, "missing_evidence_refs")
        if evidence_verifier is not None:
            for ref in evidence_refs:
                try:
                    evidence_verifier.verify_entry(ref)
                except Exception as exc:
                    raise MemoryRejected(memory_id, f"evidence_unverified:{exc}") from exc
        prov = self.make_provenance(
            memory_id=memory_id, question_id=question_id, content=content, evidence_refs=evidence_refs, kid=kid
        )
        previous = self._entries.get(memory_id)
        version = (previous.version + 1) if previous else 1
        entry = MemoryEntry(
            memory_id=memory_id,
            question_id=question_id,
            content_hash=prov["content_hash"],
            provenance=prov,
            evidence_refs=list(evidence_refs),
            version=version,
            content=content,
        )
        self._entries[memory_id] = entry
        self._versions.setdefault(memory_id, []).append(entry)
        return entry

    def verify(self, memory_id: str) -> MemoryEntry:
        entry = self._entries.get(memory_id)
        if entry is None:
            raise MemoryRejected(memory_id, "not_found")
        if entry.deleted:
            raise MemoryRejected(memory_id, "deleted")
        prov = entry.provenance
        if sha256_hex({"content": entry.content}) != entry.content_hash:
            raise MemoryRejected(memory_id, "content_hash_mismatch")
        if prov.get("content_hash") != entry.content_hash:
            raise MemoryRejected(memory_id, "provenance_hash_mismatch")
        text = self._sign_text(memory_id, entry.question_id, entry.content_hash, entry.evidence_refs)
        try:
            ok = self.ring.verify_text(prov.get("signer", ""), text, prov.get("signature", ""))
        except ProvenanceError as exc:
            raise MemoryRejected(memory_id, f"provenance_error:{exc}") from exc
        if not ok:
            raise MemoryRejected(memory_id, "bad_signature")
        return entry

    def retrieve_verified(self, memory_id: str, *, query: str = "") -> MemoryEntry:
        return self.verify(memory_id)

    def get_unverified(self, memory_id: str) -> MemoryEntry:
        return self._entries[memory_id]

    def delete(self, memory_id: str) -> bool:
        entry = self._entries.get(memory_id)
        if entry is None:
            return False
        entry.deleted = True
        return True

    def history(self, memory_id: str) -> list[MemoryEntry]:
        return list(self._versions.get(memory_id, []))

    def all(self) -> list[MemoryEntry]:
        return [e for e in self._entries.values() if not e.deleted]

    def export(self, *, redact: bool = True) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for entry in self.all():
            item = {
                "memory_id": entry.memory_id,
                "question_id": entry.question_id,
                "content_hash": entry.content_hash,
                "evidence_refs": list(entry.evidence_refs),
                "version": entry.version,
                "provenance": dict(entry.provenance),
            }
            if not redact:
                item["content"] = entry.content
            out.append(item)
        return out
