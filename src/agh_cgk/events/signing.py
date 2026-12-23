"""HMAC event signing. Uses AGH public canonical JSON helpers."""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Mapping
from typing import Any

from ..adapters.agh_adapter import canonical_bytes, sha256_hex
from .models import CognitiveEvent, ProvenanceStamp


class SignatureError(Exception):
    pass


def canonical_hash(value: Any) -> str:
    return sha256_hex(value)


class EventKeyRing:
    """Symmetric key registry; signer labels are `hmac-sha256:<kid>`."""

    def __init__(self, keys: Mapping[str, bytes | str] | None = None) -> None:
        self._keys: dict[str, bytes] = {}
        for kid, secret in (keys or {}).items():
            self.add_key(kid, secret)

    def add_key(self, kid: str, secret: bytes | str) -> None:
        if not kid or ":" in kid:
            raise ValueError(f"invalid kid: {kid!r}")
        self._keys[kid] = secret.encode("utf-8") if isinstance(secret, str) else bytes(secret)

    def has_key(self, kid: str) -> bool:
        return kid in self._keys

    @staticmethod
    def label(kid: str) -> str:
        return f"hmac-sha256:{kid}"

    @staticmethod
    def kid_from_label(signer: str) -> str:
        if not signer.startswith("hmac-sha256:"):
            raise SignatureError(f"unsupported signer: {signer}")
        return signer.split(":", 1)[1]

    def _secret(self, signer: str) -> bytes:
        kid = self.kid_from_label(signer)
        if kid not in self._keys:
            raise SignatureError(f"unknown key: {kid}")
        return self._keys[kid]

    def sign_text(self, kid: str, text: str) -> str:
        if kid not in self._keys:
            raise SignatureError(f"unknown key: {kid}")
        return hmac.new(self._keys[kid], text.encode("utf-8"), hashlib.sha256).hexdigest()

    def verify_text(self, signer: str, text: str, signature: str) -> bool:
        try:
            expected = self.sign_text(self.kid_from_label(signer), text)
        except SignatureError:
            return False
        return hmac.compare_digest(expected, signature)

    def stamp(self, kid: str, source_hash: str, canonical_text: str) -> ProvenanceStamp:
        return ProvenanceStamp(
            signer=self.label(kid),
            signature=self.sign_text(kid, canonical_text),
            source_hash=source_hash,
        )


def event_signing_text(event: CognitiveEvent) -> str:
    """Canonical text of an event excluding provenance.signature."""
    data = event.model_dump(mode="json")
    prov = data.get("provenance")
    if not isinstance(prov, dict):
        raise SignatureError("event has no provenance")
    prov = dict(prov)
    prov.pop("signature", None)
    data["provenance"] = prov
    return canonical_bytes(data).decode("utf-8")


def sign_event(event: CognitiveEvent, ring: EventKeyRing, kid: str) -> CognitiveEvent:
    """Return a copy of event with a fresh provenance signature."""
    if ring.sign_text(kid, "probe") == "":
        raise SignatureError("empty signature")
    source_hash = canonical_hash(event.payload)
    unsigned = event.model_copy(
        update={"provenance": ProvenanceStamp(signer=ring.label(kid), signature="0", source_hash=source_hash)}
    )
    text = event_signing_text(unsigned)
    signature = ring.sign_text(kid, text)
    return unsigned.model_copy(
        update={"provenance": ProvenanceStamp(signer=ring.label(kid), signature=signature, source_hash=source_hash)}
    )


def verify_event(event: CognitiveEvent, ring: EventKeyRing) -> None:
    prov = event.provenance
    if prov is None:
        raise SignatureError("missing provenance")
    if prov.source_hash != canonical_hash(event.payload):
        raise SignatureError("source_hash does not match payload")
    try:
        text = event_signing_text(event)
    except SignatureError as exc:
        raise SignatureError(str(exc)) from exc
    if not ring.verify_text(prov.signer, text, prov.signature):
        raise SignatureError("bad event signature")
