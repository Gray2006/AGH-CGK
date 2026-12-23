"""Persona evidence graph: every signal carries evidence edges and provenance."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import canonical_bytes, sha256_hex


class PersonaRejected(Exception):
    pass


@dataclass
class PersonaSignal:
    signal_id: str
    attribute: str
    value_hash: str
    evidence_refs: list[str]
    provenance: dict[str, Any]
    confidence: float
    user_visible: bool
    version: int


@dataclass
class PersonaGraph:
    """Evidence-backed persona attributes. Updates without evidence are rejected."""

    ring: Any
    _signals: dict[str, PersonaSignal] = field(default_factory=dict, init=False, repr=False)
    _versions: dict[str, list[PersonaSignal]] = field(default_factory=dict, init=False, repr=False)
    _deleted: set[str] = field(default_factory=set, init=False, repr=False)
    _edge_index: dict[str, set[str]] = field(default_factory=dict, init=False, repr=False)

    @staticmethod
    def _value_hash(value: str) -> str:
        return sha256_hex({"persona_value": value})

    def update_with_evidence(
        self,
        *,
        signal_id: str,
        attribute: str,
        value: str,
        evidence_refs: list[str],
        confidence: float,
        kid: str,
        user_visible: bool = True,
    ) -> PersonaSignal:
        if not evidence_refs:
            raise PersonaRejected("persona update requires at least one evidence edge")
        if not attribute.strip():
            raise PersonaRejected("persona attribute must not be blank")
        if not 0.0 <= confidence <= 1.0:
            raise PersonaRejected("confidence must be within [0, 1]")
        value_hash = self._value_hash(value)
        prov = {
            "signer": self.ring.label(kid),
            "evidence_refs": list(evidence_refs),
            "source_hash": sha256_hex({"attribute": attribute, "value_hash": value_hash}),
        }
        text = canonical_bytes(
            {
                "signal_id": signal_id,
                "attribute": attribute,
                "value_hash": value_hash,
                "evidence_refs": list(evidence_refs),
            }
        ).decode("utf-8")
        prov["signature"] = self.ring.sign_text(kid, text)
        version = len(self._versions.get(attribute, [])) + 1
        signal = PersonaSignal(
            signal_id=signal_id,
            attribute=attribute,
            value_hash=value_hash,
            evidence_refs=list(evidence_refs),
            provenance=prov,
            confidence=float(confidence),
            user_visible=bool(user_visible),
            version=version,
        )
        self._signals[attribute] = signal
        self._versions.setdefault(attribute, []).append(signal)
        for ref in evidence_refs:
            self._edge_index.setdefault(ref, set()).add(signal_id)
        return signal

    def verify(self, attribute: str) -> PersonaSignal:
        signal = self._signals.get(attribute)
        if signal is None or attribute in self._deleted:
            raise PersonaRejected(f"unknown persona attribute: {attribute}")
        for ref in signal.evidence_refs:
            if ref not in self._edge_index:
                raise PersonaRejected(f"dangling evidence edge: {ref}")
        text = canonical_bytes(
            {
                "signal_id": signal.signal_id,
                "attribute": signal.attribute,
                "value_hash": signal.value_hash,
                "evidence_refs": list(signal.evidence_refs),
            }
        ).decode("utf-8")
        if not self.ring.verify_text(signal.provenance["signer"], text, signal.provenance["signature"]):
            raise PersonaRejected(f"bad persona signature: {attribute}")
        return signal

    def view(self, *, redact: bool = True) -> list[dict[str, Any]]:
        out = []
        for attribute, signal in self._signals.items():
            if attribute in self._deleted:
                continue
            out.append(
                {
                    "signal_id": signal.signal_id,
                    "attribute": attribute,
                    "value_hash": signal.value_hash,
                    "evidence_refs": list(signal.evidence_refs),
                    "confidence": signal.confidence,
                    "user_visible": signal.user_visible,
                    "version": signal.version,
                    "provenance": dict(signal.provenance)
                    if not redact
                    else {k: v for k, v in signal.provenance.items() if k != "signature"},
                }
            )
        return out

    def export(self, *, redact: bool = True) -> dict[str, Any]:
        """Full user-facing export of the persona graph (no raw values by default)."""
        return {
            "redacted": redact,
            "signals": self.view(redact=redact),
            "history": {attr: self.history(attr) for attr in self._versions},
        }

    def delete(self, attribute: str) -> bool:
        if attribute not in self._signals:
            return False
        self._deleted.add(attribute)
        return True

    def history(self, attribute: str) -> list[dict[str, Any]]:
        return [
            {
                "signal_id": s.signal_id,
                "version": s.version,
                "value_hash": s.value_hash,
                "evidence_refs": list(s.evidence_refs),
            }
            for s in self._versions.get(attribute, [])
        ]

    def evidence_edges(self, signal_id: str) -> list[str]:
        return [ref for ref, sigs in self._edge_index.items() if signal_id in sigs]
