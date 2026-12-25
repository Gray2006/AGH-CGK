"""Append-only signed event store with idempotency, TTL leases and L1 replay."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..adapters.agh_adapter import EventLog, LogTampered
from .clock import Clock, SystemClock
from .models import SUPPORTED_SCHEMA_MAJOR, CognitiveEvent
from .replay import ReplayResult, apply_event, reduce_events, state_digest
from .schema import MissingPayloadField, UnknownEventError, validate_payload
from .signing import EventKeyRing, SignatureError, sign_event, verify_event


class IdempotencyConflict(Exception):
    """Same idempotency key reused for a different event body."""


class EventStore:
    """Hash-chained event log (AGH EventLog) with signed cognitive events.

    Events live in `payload` of the AGH log entry under the "event" key plus a
    `state_digest` snapshot. The raw event bytes are kept so signature
    verification happens on the exact signed object.
    """

    def __init__(
        self,
        path: str | Path | None,
        ring: EventKeyRing,
        kid: str,
        *,
        clock: Clock | None = None,
        allow_unknown: bool = False,
        strict_sync: bool = True,
    ) -> None:
        self.path = Path(path) if path else None
        self.ring = ring
        self.kid = kid
        self.clock = clock or SystemClock()
        self.allow_unknown = allow_unknown
        self.strict_sync = strict_sync
        self._log = EventLog(self.path, clock=self.clock.now_ms)
        self._events: list[CognitiveEvent] = []
        self._idempotency: dict[tuple[str, str], CognitiveEvent] = {}
        self._degraded: list[dict[str, Any]] = []
        self._state: dict[str, Any] | None = None
        self._load()

    # ---------------------------------------------------------------- load
    def _load(self) -> None:
        self._events.clear()
        self._idempotency.clear()
        self._degraded.clear()
        self._state = None
        events: list[CognitiveEvent] = []
        for entry in self._log.entries:
            if entry.type == "degraded.unknown":
                self._degraded.append(dict(entry.payload))
                continue
            if entry.type != "cognitive.event":
                continue
            raw = entry.payload.get("event")
            if not isinstance(raw, dict):
                raise LogTampered(f"entry seq={entry.seq} has no event payload")
            event = CognitiveEvent.model_validate(raw)
            if (
                event.event_type
                not in __import__("agh_cgk.events.schema", fromlist=["KNOWN_EVENT_TYPES"]).KNOWN_EVENT_TYPES
            ):
                if not self.allow_unknown:
                    raise UnknownEventError(f"unknown event type in log: {event.event_type}")
                self._degraded.append({"event_type": event.event_type, "idempotency_key": event.idempotency_key})
                continue
            try:
                verify_event(event, self.ring)
            except SignatureError as exc:
                raise SignatureError(f"log event seq={entry.seq} failed verification: {exc}") from exc
            key = (event.session_id, event.idempotency_key)
            if key in self._idempotency:
                raise LogTampered(f"duplicate idempotency key in log: {key}")
            self._idempotency[key] = event
            events.append(event)
        self._events = events

    @property
    def events(self) -> tuple[CognitiveEvent, ...]:
        return tuple(self._events)

    @property
    def degraded(self) -> tuple[dict[str, Any], ...]:
        return tuple(self._degraded)

    def rotate_signing_key(self, kid: str) -> None:
        """Switch to a new kid for future events.

        Old events stay verifiable as long as the old key remains in the ring;
        the ring itself is never mutated here.
        """
        if not self.ring.has_key(kid):
            raise SignatureError(f"unknown key: {kid}")
        self.kid = kid

    def rotate_file(self, new_path: str | Path) -> Path:
        """Start writing to a new log file; the old file is left intact as an archive."""
        from ..adapters.agh_adapter import EventLog

        target = Path(new_path)
        if target.exists() and target.stat().st_size > 0:
            raise FileExistsError(f"rotation target already has content: {target}")
        old_path = self.path
        self.path = target
        self._log = EventLog(target, clock=self.clock.now_ms)
        self._events = []
        self._idempotency = {}
        self._degraded = []
        self._state = None
        return old_path or Path("")

    def head(self) -> str:
        return self._log.head()

    def verify(self) -> bool:
        self._log.verify()
        for event in self._events:
            verify_event(event, self.ring)
        return True

    # ---------------------------------------------------------------- write
    def append(
        self,
        event: CognitiveEvent,
        *,
        allow_duplicate: bool = False,
    ) -> CognitiveEvent:
        try:
            validate_payload(event.event_type, event.payload)
        except UnknownEventError:
            if not self.allow_unknown:
                raise
            signed = sign_event(event, self.ring, self.kid)
            self._log.append(
                "degraded.unknown", {"event_type": event.event_type, "event": signed.model_dump(mode="json")}
            )
            self._degraded.append({"event_type": event.event_type, "idempotency_key": event.idempotency_key})
            return signed
        key = (event.session_id, event.idempotency_key)
        existing = self._idempotency.get(key)
        if existing is not None:
            if allow_duplicate:
                return existing
            same = existing.model_copy(update={"event_id": event.event_id, "provenance": event.provenance}) == event
            if not same:
                raise IdempotencyConflict(f"idempotency key reused: {key}")
            return existing
        signed = sign_event(event, self.ring, self.kid)
        verify_event(signed, self.ring)
        if self._state is None:
            self._state = reduce_events(self._events)
        apply_event(self._state, signed)
        state = self._state
        digest = state_digest(state)
        self._log.append(
            "cognitive.event",
            {"event": signed.model_dump(mode="json"), "state_digest": digest},
        )
        self._events.append(signed)
        self._idempotency[key] = signed
        return signed

    def append_many(self, events: list[CognitiveEvent], *, allow_duplicate: bool = False) -> list[CognitiveEvent]:
        """Append a batch of events in order, identical semantics to repeated `append`."""
        return [self.append(event, allow_duplicate=allow_duplicate) for event in events]

    def replay(self) -> ReplayResult:
        self.verify()
        if self._state is None:
            self._state = reduce_events(self._events)
        state = self._state
        return ReplayResult(tuple(self._events), state, state_digest(state))

    def check_recorded_digests(self) -> list[int]:
        """Walk the AGH log, recompute each step digest, return mismatched seqs."""
        mismatches: list[int] = []
        state = reduce_events(())
        for entry in self._log.entries:
            if entry.type != "cognitive.event":
                continue
            event = CognitiveEvent.model_validate(entry.payload["event"])
            apply_event(state, event)
            digest = state_digest(state)
            if entry.payload.get("state_digest") != digest:
                mismatches.append(entry.seq)
        return mismatches

    def export(self, out: str | Path, *, redact: bool = False) -> Path:
        """Export a verifiable audit bundle; redact drops payload contents."""
        import json

        bundle_events = []
        for event in self._events:
            item = event.model_dump(mode="json")
            if redact:
                item["payload"] = {"redacted": True}
                item["provenance"] = {
                    "signer": event.provenance.signer if event.provenance else "",
                    "signature": "redacted",
                    "source_hash": event.provenance.source_hash if event.provenance else "",
                }
            bundle_events.append(item)
        from ..audit_bundle import BUNDLE_SCHEMA_VERSION, anchor_hash

        bundle = {
            "bundle_schema": "agh-cgk-audit-bundle/2.0",
            "bundle_version": BUNDLE_SCHEMA_VERSION,
            "version": 2,
            "redacted": redact,
            "head": self.head(),
            "event_count": len(bundle_events),
            "events": bundle_events,
            "degraded": list(self._degraded),
        }
        bundle["state_digest"] = "" if redact else state_digest(reduce_events(self._events))
        bundle["anchors"] = [
            {
                "method": "chain-head",
                "witness": "agh-cgk",
                "bundle_hash": anchor_hash(bundle),
                "anchored_at": self.clock.now_iso(),
            }
        ]
        path = Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def count(self, event_type: str) -> int:
        return sum(1 for e in self._events if e.event_type == event_type)


def make_event(
    *,
    event_type: str,
    session_id: str,
    agent_id: str,
    purpose: str,
    payload: dict[str, Any],
    idempotency_key: str,
    task_id: str = "",
    parent_event_id: str | None = None,
    created_at: str = "1970-01-01T00:00:00+00:00",
    event_id: str | None = None,
    schema_version: str = "1.0",
) -> CognitiveEvent:
    import uuid

    return CognitiveEvent(
        event_id=event_id or f"evt-{uuid.uuid4().hex}",
        event_type=event_type,
        schema_version=schema_version,
        session_id=session_id,
        task_id=task_id,
        agent_id=agent_id,
        parent_event_id=parent_event_id,
        idempotency_key=idempotency_key,
        created_at=created_at,
        purpose=purpose,
        payload=payload,
    )


__all__ = [
    "SUPPORTED_SCHEMA_MAJOR",
    "EventStore",
    "IdempotencyConflict",
    "MissingPayloadField",
    "UnknownEventError",
    "make_event",
]
