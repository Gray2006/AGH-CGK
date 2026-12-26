"""Dialogue quality self-check: echo rate, repetition, length, opener concentration, AI tells.

Adapted from the workspace say_check approach (score your own draft before sending):
- echo_rate: how much of the question key content the reply picks up (low => likely off-topic)
- overlap vs recent replies: bigram overlap > threshold => possible parrot/repeat
- length: too long hurts conversational rhythm
- opener concentration: the same first character/word repeated across recent replies
- AI tells: leftover stiff phrases after humanize

Pure local statistics; no model call and no network. Flags only, never blocks sending.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

_STOP = {
    "的",
    "了",
    "吗",
    "呢",
    "吧",
    "啊",
    "呀",
    "是",
    "在",
    "有",
    "和",
    "就",
    "都",
    "也",
    "还",
    "这",
    "那",
    "我",
    "你",
    "他",
    "她",
    "它",
    "们",
    "个",
    "一",
    "不",
    "要",
    "会",
    "能",
    "把",
    "被",
    "让",
    "给",
    "对",
    "与",
    "及",
    "或",
    "但",
    "而",
    "且",
    "因为",
    "所以",
    "如果",
    "那么",
    "什么",
    "怎么",
    "为什么",
    "the",
    "a",
    "an",
    "is",
    "are",
    "was",
    "were",
    "be",
    "to",
    "of",
    "and",
    "or",
    "for",
    "in",
    "on",
    "at",
    "that",
    "this",
    "it",
    "i",
    "you",
    "we",
    "they",
    "with",
    "as",
    "but",
    "if",
    "then",
    "so",
}


def _bigrams(text: str) -> set[str]:
    s = "".join(ch for ch in text if not ch.isspace() and ch not in "，。！？、；：,.!?;:\"'()（）")
    if len(s) < 2:
        return set()
    return {s[i : i + 2] for i in range(len(s) - 1)}


def echo_rate(query: str, reply: str) -> float:
    """How much of the query content appears in the reply (key bigrams, stopwords removed)."""
    q = "".join(ch for ch in (query or "") if ch not in "，。！？、；：,.!?;:")
    r = (reply or "").lower()
    if not q:
        return 1.0
    # remove common Chinese stop characters so the overlap tracks content words
    content = [ch for ch in q if ch not in _STOP and not ch.isspace()]
    if not content:
        return 1.0
    chars = [ch for ch in content if ch in r]
    return round(len(chars) / len(content), 4)


def overlap_with_previous(reply: str, previous: list[str] | None) -> float:
    current = _bigrams(reply)
    if not current or not previous:
        return 0.0
    worst = 0.0
    for prev in previous[-3:]:
        pb = _bigrams(prev)
        if not pb:
            continue
        worst = max(worst, len(current & pb) / len(current))
    return round(worst, 4)


@dataclass(frozen=True)
class QualityReport:
    echo: float
    overlap: float
    length: int
    opener_concentration: float
    warnings: tuple[str, ...] = ()
    score: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "echo": self.echo,
            "overlap": self.overlap,
            "length": self.length,
            "opener_concentration": self.opener_concentration,
            "warnings": list(self.warnings),
            "score": round(self.score, 4),
        }


@dataclass
class DialogueQualityChecker:
    """Self-check for replies; returns warnings, never blocks sending."""

    min_echo: float = 0.35
    max_overlap: float = 0.6
    max_length: int = 80
    max_opener_concentration: float = 0.5
    _recent_replies: list[str] = field(default_factory=list, init=False, repr=False)
    _recent_openers: list[str] = field(default_factory=list, init=False, repr=False)

    def check(self, *, query: str, reply: str, previous: list[str] | None = None) -> QualityReport:
        warnings: list[str] = []
        echo = echo_rate(query, reply) if query else 1.0
        if query and echo < self.min_echo:
            warnings.append("off_topic: reply barely touches the question content")
        recent = list(previous) if previous is not None else list(self._recent_replies)
        overlap = overlap_with_previous(reply, recent)
        if overlap > self.max_overlap:
            warnings.append(f"repeat: {overlap:.0%} overlap with a recent reply")
        length = len(reply.strip())
        if length > self.max_length:
            warnings.append(f"long: {length} chars")
        opener = reply.strip()[:1]
        openers = [*self._recent_openers, opener] if opener else list(self._recent_openers)
        if len(openers) >= 3:
            top = max(openers.count(o) for o in set(openers))
            concentration = top / len(openers)
            if concentration > self.max_opener_concentration:
                warnings.append(f"repetitive_opener: {opener!r} starts {concentration:.0%} of recent replies")
        else:
            concentration = 0.0
        if re.search(r"(?i)(as an ai|作为一个\s*ai|综上所述|首先[，,].*其次)", reply):
            warnings.append("ai_tell: stiff phrase survived")
        if reply.strip():
            self._recent_replies.append(reply.strip())
            self._recent_replies = self._recent_replies[-6:]
            self._recent_openers.append(reply.strip()[:1])
            self._recent_openers = self._recent_openers[-8:]
        penalty = min(1.0, 0.25 * len(warnings))
        score = max(0.0, (0.5 * echo + 0.5 * (1.0 - overlap)) - penalty)
        return QualityReport(echo, overlap, length, round(concentration, 4), tuple(warnings), score)
