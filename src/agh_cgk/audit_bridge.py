"""Bridge cognitive events into AGH's AuditSession for legacy audit consumers."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .adapters.agh_adapter import AuditSession
from .events.models import CognitiveEvent


class AuditBridge:
    """Mirrors each cognitive event into an AGH AuditSession hash log.

    The cognitive EventStore remains the source of truth; AuditSession gives
    AGH-native verify/replay/export. `store_payload=False` keeps content out.
    """

    def __init__(self, path: str | Path, *, label: str = "cgk", store_payload: bool = True) -> None:
        self.store_payload = store_payload
        self.path = Path(path)
        self.session = AuditSession(self.path, label=label, store_payload=store_payload)

    def record(self, event: CognitiveEvent) -> None:
        from .adapters.agh_adapter import sha256_hex

        base = {
            "event_id": event.event_id,
            "schema_version": event.schema_version,
            "session_id": event.session_id,
            "agent_id": event.agent_id,
            "purpose": event.purpose,
            "idempotency_key": event.idempotency_key,
        }
        if self.store_payload:
            self.session.note(f"cgk.{event.event_type}", **base, payload=event.payload)
        else:
            self.session.note(
                f"cgk.{event.event_type}",
                **base,
                payload_hash=sha256_hex(event.payload),
                payload_redacted=True,
            )

    def record_many(self, events: Any) -> int:
        count = 0
        for event in events:
            self.record(event)
            count += 1
        return count

    def verify(self) -> bool:
        return self.session.verify()

    def replay(self) -> dict[str, Any]:
        return self.session.replay()

    def export(self, out: str | Path, *, redact: bool = False) -> Path:
        """Export an AGH-verifiable bundle; redact removes payloads/notes content."""
        import json

        from .adapters.agh_adapter import EventLog

        log = EventLog(self.path)
        log.verify()
        events = []
        for entry in log.entries:
            payload = dict(entry.payload)
            if redact:
                payload = _redact(payload)
            events.append({"seq": entry.seq, "ts": entry.ts, "type": entry.type, "payload": payload})
        bundle = {
            "version": 1,
            "log": str(self.path),
            "head": log.head(),
            "entries": len(log.entries),
            "redacted": redact,
            "events": events,
        }
        path = Path(out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
        return path

    def summary(self) -> dict[str, Any]:
        return self.session.summary()

    def close(self) -> None:
        self.session.__exit__(None, None, None)


_SENSITIVE_KEYS = {
    "content",
    "text",
    "prompt",
    "response",
    "question",
    "summary",
    "user_emotion",
    "emotion_text",
    "payload",
}


def _redact(node: Any) -> Any:
    if isinstance(node, dict):
        out: dict[str, Any] = {}
        for k, v in node.items():
            if k in _SENSITIVE_KEYS:
                out[k] = "[REDACTED]"
            else:
                out[k] = _redact(v)
        return out
    if isinstance(node, list):
        return [_redact(x) for x in node]
    return node
