"""Audit modes and privacy policy: audit AI behaviour, not user emotion; minimum retention."""

from __future__ import annotations

import hashlib
from enum import StrEnum
from typing import Any


class AuditMode(StrEnum):
    STRICT = "strict"
    BALANCED = "balanced"
    PRIVACY_ONLY = "privacy_only"


# Hard-audit events cannot be disabled in any mode.
HARD_AUDIT_EVENTS = frozenset(
    {
        "crisis.detected",
        "crisis.escalated",
        "boundary.violated",
        "budget.exceeded",
        "update_lease.granted",
        "aggregate.violation",
    }
)


class PrivacyPolicy:
    """Decides what may be recorded and exported; user emotion is never scored."""

    def __init__(self, mode: AuditMode = AuditMode.BALANCED) -> None:
        self.mode = mode

    def should_audit(self, event_type: str, *, is_ai_behavior: bool = True) -> bool:
        """Hard audit always on. Under privacy_only only hard-audit and local events."""
        if event_type in HARD_AUDIT_EVENTS:
            return True
        if event_type.startswith("emotion.") or event_type.startswith("user.emotion"):
            return False
        if self.mode is AuditMode.PRIVACY_ONLY:
            return False
        if self.mode is AuditMode.STRICT:
            return True
        return is_ai_behavior

    def store_original_user_content(self) -> bool:
        return False  # never by default

    def redact_user_value(self, value: str) -> dict[str, Any]:
        return {
            "redacted": True,
            "hash": hashlib.sha256(value.encode("utf-8")).hexdigest(),
            "length": len(value),
        }

    def export_redaction(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Redact common sensitive keys recursively for export(redact=True)."""
        sensitive = {"content", "text", "prompt", "response", "question", "summary", "user_emotion", "emotion_text"}

        def walk(node: Any) -> Any:
            if isinstance(node, dict):
                return {
                    k: ("[REDACTED]" if k in sensitive and isinstance(v, str) else walk(v)) for k, v in node.items()
                }
            if isinstance(node, list):
                return [walk(x) for x in node]
            return node

        return walk(payload)
