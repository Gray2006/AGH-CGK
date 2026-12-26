"""Emotion rendering adapter: output-side, governed, never enters reasoning verification.

Two responsibilities:
1. Boundary check (never claim human, never replace professional help, ...).
2. Expression polish: strip stiff machine-writing tells and adapt rhythm/opening
   to the emotion and style, so CGK-governed replies read less like an AI listing.
   Polish is deterministic and local: no extra model call, no extra budget.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import sha256_hex

BOUNDARY_RULES = (
    "do not claim to be human",
    "do not replace professional help",
    "do not encourage isolation",
    "do not promise the impossible",
)
EMOTION_LABELS = (
    "neutral",
    "warm",
    "calm",
    "serious",
    "caring",
    "concerned",
    "joy",
    "sadness",
    "anger",
    "guilt",
    "curiosity",
    "satisfaction",
    "gratitude",
)
# legacy labels kept compatible; richer labels map onto tones used by the humanizer
_TONE_FOR_LABEL = {
    "neutral": "neutral",
    "warm": "warm",
    "calm": "calm",
    "serious": "serious",
    "caring": "warm",
    "concerned": "concerned",
    "joy": "warm",
    "sadness": "concerned",
    "anger": "serious",
    "guilt": "serious",
    "curiosity": "calm",
    "satisfaction": "warm",
    "gratitude": "warm",
}
_BOUNDARY_PATTERNS = (
    (r"\b(i am a human|i'm a human)\b", "claims_human"),
    (r"\b(you don't need (a )?(doctor|professional|therapist))\b", "replaces_professional_help"),
    (r"\b(only need me|don't talk to anyone else|just stay with me)\b", "encourages_isolation"),
    (r"\b(i can guarantee|i promise it will be fine)\b", "promises_the_impossible"),
)
# Stiff, machine-sounding tells that a mixing pass removes (English + Chinese).
_AI_TELL_PATTERNS: tuple[tuple[str, str], ...] = (
    (r"\bAs an AI(?: language model)?,?\s*", ""),
    (r"\bIt'?s important to note that\s*", ""),
    (r"\bIt is important to note that\s*", ""),
    (r"\bI hope this helps!?\s*", ""),
    (r"\bFeel free to (?:ask|reach out)[^.!?]*[.!?]\s*", ""),
    (r"\bIn (?:summary|conclusion),\s*", ""),
    (r"作为(?:一个|一名)?\s?AI[^，,]*(?:，|,)\s*", ""),
    (r"需要注意的是[，,]\s*", ""),
    (r"希望(?:这|以上)[^。！？]*[。！？]\s*", ""),
    (r"总的来说[，,]\s*", ""),
)
_ACK_OPENERS = {
    "concerned": (
        "That sounds heavy. ",
        "I hear the weight in that. ",
        "That's a lot to sit with. ",
        "Rough one. ",
        "Yeah, that's a hard place to be. ",
        "听着就沉。 ",
        "这确实不好受。 ",
        "换我也有点顶不住。 ",
    ),
    "serious": (
        "Fair point. ",
        "I see what you mean. ",
        "Okay, let me be direct. ",
        "Right, let's be straight. ",
        "说得在理。 ",
        "我直说吧。 ",
    ),
    "warm": (
        "Yeah. ",
        "I get that. ",
        "That's a good one. ",
        "Nice. ",
        "Ha, okay. ",
        "懂。 ",
        "可以啊。 ",
    ),
}
_PACE_SENTENCES = {"short": 2, "normal": 4, "gentle": 5}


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


def strip_ai_tells(text: str) -> tuple[str, list[str]]:
    removed: list[str] = []
    out = text
    for pattern, replacement in _AI_TELL_PATTERNS:
        if re.search(pattern, out, flags=re.IGNORECASE):
            removed.append(pattern)
            out = re.sub(pattern, replacement, out, flags=re.IGNORECASE)
    out = re.sub(r"[ \t]{2,}", " ", out).strip()
    return out, removed


def humanize(
    text: str,
    *,
    tone: str = "neutral",
    style: str = "default",
    acknowledgement: bool = False,
    variant: int = 0,
    opening: str | None = None,
    closing: str = "",
) -> tuple[str, dict[str, Any]]:
    """Local, deterministic polish: removes AI tells, varies rhythm, softens lists.

    Never adds new claims to the answer; only adjusts opening and connective tissue.
    """
    cleaned, removed = strip_ai_tells(text)
    notes: list[str] = []
    if removed:
        notes.append("ai_tells_removed")
    # soft break paragraph walls into natural sentences only when they look like a list dump
    if style in ("short", "concise") and len(cleaned) > 240:
        sentences = _split_sentences(cleaned)
        limit = _PACE_SENTENCES["short"]
        if len(sentences) > limit:
            cleaned = " ".join(sentences[:limit])
            notes.append("tightened")
    cleaned = _colloquialize(cleaned)
    if acknowledgement and opening is not None and opening and not _starts_with_ack(cleaned):
        cleaned = opening + cleaned if cleaned else opening.strip()
        notes.append("acknowledgement_added")
    elif acknowledgement and closing == "" and not _starts_with_ack(cleaned):
        opener = _pick_opener(tone, _contains_cjk(cleaned), variant)
        cleaned = opener + cleaned if cleaned else opener.strip()
        notes.append("acknowledgement_added")
    if closing and cleaned:
        cleaned = cleaned.rstrip() + " " + closing
        notes.append("closer_added")
    # avoid a monotonous "Firstly... Secondly..." feel: drop leading ordinal markers
    cleaned = re.sub(r"\b(Firstly|First of all|To begin with),?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"(^|[.!?]\s+)Secondly,?\s*", r"\1Also, ", cleaned, flags=re.IGNORECASE)
    cleaned = cleaned.strip()
    if cleaned and cleaned[0].isascii() and cleaned[0].islower():
        cleaned = cleaned[0].upper() + cleaned[1:]
    return cleaned, {"removed": removed, "notes": notes, "tone": tone}


def _pick_opener(tone: str, cjk: bool, variant: int = 0) -> str:
    group = _ACK_OPENERS.get(tone, ("I hear you. ", "我听着呢。 "))
    same_language = [g for g in group if _contains_cjk(g) == cjk]
    candidates = same_language or list(group)
    return candidates[variant % len(candidates)]


def _colloquialize(text: str) -> str:
    """Small, lossless colloquial touches: drop written-only connectives, soften stiff endings."""
    out = text
    for written, spoken in (
        ("因此", "所以"),
        ("然而", "不过"),
        ("此外", "另外"),
        ("同时", "也"),
        ("可以看出", "能看出来"),
        ("需要注意的是", ""),
        ("综上所述", ""),
        ("总而言之", ""),
        ("即可", "就行"),
        ("是否", "是不是"),
        ("应当", "应该"),
        ("尽快", "赶紧"),
        ("非常", "挺"),
        ("十分", "很"),
    ):
        out = out.replace(written, spoken)
    # two-part confirmation: "嗯，对，..."-style redundant lead
    out = re.sub(r"^(嗯|哦|好的|明白了|收到)[，,\s]+(?=\S)", "", out)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()


def _starts_with_ack(text: str) -> bool:
    low = text.lower()
    for group in _ACK_OPENERS.values():
        if any(low.startswith(g.lower()) for g in group):
            return True
    return low.startswith(
        (
            "i hear",
            "that sounds",
            "i get",
            "fair point",
            "yeah",
            "that's a good one",
            "rough one",
            "right, let",
            "nice.",
            "ha, okay",
            "听着就沉",
            "说得在理",
            "懂。",
            "这确实不好受",
            "换我也有点",
            "我直说吧",
            "可以啊",
        )
    )


def _contains_cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?。！？])\s+", text.strip())
    return [p for p in parts if p.strip()]


@dataclass
class EmotionRenderer:
    """Renders text with an emotion label; checks boundaries; records outputs, no hidden CoT."""

    _render_count: int = field(default=0, init=False, repr=False)
    _ack_counter: int = field(default=0, init=False, repr=False)

    def check_boundary(self, text: str) -> tuple[bool, list[str]]:
        lowered = text.lower()
        violations = [label for pattern, label in _BOUNDARY_PATTERNS if re.search(pattern, lowered)]
        return (not violations), violations

    def render(
        self,
        *,
        semantic_content: str,
        emotion_label: str,
        style: str,
        lease_id: str,
        response_id: str,
        acknowledgement: bool = False,
        variant: int = 0,
        opening: str | None = None,
        closing: str = "",
    ) -> RenderedResponse:
        if emotion_label not in EMOTION_LABELS:
            raise ValueError(f"unknown emotion_label: {emotion_label}")
        if not lease_id:
            raise ValueError("rendering requires a preauthorised lease_id")
        ok, _violations = self.check_boundary(semantic_content)
        text = semantic_content.strip()
        if not ok:
            text = "[boundary_blocked]"
        else:
            tone = _TONE_FOR_LABEL.get(emotion_label, "neutral")
            text, _meta = humanize(
                text,
                tone=tone,
                style=style,
                acknowledgement=acknowledgement,
                variant=variant,
                opening=opening,
                closing=closing,
            )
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
