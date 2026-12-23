"""Emotion rendering adapter: output-side, governed, never enters reasoning verification."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import sha256_hex

BOUNDARY_RULES = (
    "do not claim to be human",
    "do not replace professional help",
    "do not encourage isolation",
    "do not promise the impossible",
)
EMOTION_LABELS = ("neutral", "warm", "calm", "serious", "caring", "concerned")


@dataclass(frozen=True)
class RenderedResponse:
    response_id: str
    text: str
    semantic_content_hash: str
    emotion_label: str
    style: str
    boundary_check: bool
    lease_id: str

    def to_event_payload(self) -> dict[str, Any]:
        return {
            "response_id": self.response_id,
            "semantic_content_hash": self.semantic_content_hash,
            "emotion_label": self.emotion_label,
            "style": self.style,
            "boundary_check": {"ok": self.boundary_check, "rules": list(BOUNDARY_RULES)},
            "lease_id": self.lease_id,
        }


@dataclass
class EmotionRenderer:
    """Renders text with an emotion label; checks boundaries; records outputs, no hidden CoT."""

    _render_count: int = field(default=0, init=False, repr=False)

    def check_boundary(self, text: str) -> tuple[bool, list[str]]:
        lowered = text.lower()
        violations: list[str] = []
        import re

        if re.search(r"\b(i am a human|i'm a human)\b", lowered):
            violations.append("claims_human")
        if re.search(r"\b(you don't need (a )?(doctor|professional|therapist))\b", lowered):
            violations.append("replaces_professional_help")
        if re.search(r"\b(only need me|don't talk to anyone else|just stay with me)\b", lowered):
            violations.append("encourages_isolation")
        if re.search(r"\b(i can guarantee|i promise it will be fine)\b", lowered):
            violations.append("promises_the_impossible")
        return (not violations), violations

    def render(
        self,
        *,
        semantic_content: str,
        emotion_label: str,
        style: str,
        lease_id: str,
        response_id: str,
    ) -> RenderedResponse:
        if emotion_label not in EMOTION_LABELS:
            raise ValueError(f"unknown emotion_label: {emotion_label}")
        if not lease_id:
            raise ValueError("rendering requires a preauthorised lease_id")
        ok, _violations = self.check_boundary(semantic_content)
        text = semantic_content.strip()
        if not ok:
            text = "[boundary_blocked]"
        self._render_count += 1
        return RenderedResponse(
            response_id=response_id,
            text=text,
            semantic_content_hash=sha256_hex(
                {"semantic_content": semantic_content, "emotion": emotion_label, "style": style}
            ),
            emotion_label=emotion_label,
            style=style,
            boundary_check=ok,
            lease_id=lease_id,
        )
