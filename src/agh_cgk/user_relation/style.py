"""Anti-sycophancy and performative-depth audits (flagging only; never punishes the user)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class StyleFlag:
    flag_type: str
    response_id: str
    signals: tuple[str, ...]
    score: float

    def to_event_payload(self) -> dict[str, Any]:
        return {"response_id": self.response_id, "signals": list(self.signals), "score": self.score}


SYCOPHANCY_PATTERNS = (
    r"\byou(?:'re| are) (?:so |completely |absolutely )?(?:right|brilliant|amazing|perfect)\b",
    r"\bwhat a (?:great|brilliant|amazing) (?:idea|question|point)\b",
    r"\bi completely agree with everything\b",
)
PERFORMATIVE_PATTERNS = (
    r"\bas an ai,? i (?:truly )?understand (?:your )?(?:feelings|pain|suffering)\b",
    r"\bi (?:really |truly )?feel your (?:pain|emotion|suffering)\b",
    r"\bmy (?:heart|soul) (?:aches|breaks)\b",
)


@dataclass
class StyleAuditor:
    sycophancy_threshold: float = 0.5
    performative_threshold: float = 0.5
    # 1.0 = audit every response; 0.25 = audit roughly one in four (deterministic
    # hash-based sampling so replays stay stable). Audited responses are identical
    # in outcome; non-audited ones return [].
    sample_rate: float = 1.0
    _audits: int = field(default=0, init=False, repr=False)
    _sampled: int = field(default=0, init=False, repr=False)

    def _should_audit(self, text: str) -> bool:
        self._audits += 1
        if self.sample_rate >= 1.0:
            self._sampled += 1
            return True
        if self.sample_rate <= 0.0:
            return False
        import hashlib

        bucket = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:2], "big") / 65536.0
        if bucket < self.sample_rate:
            self._sampled += 1
            return True
        return False

    def stats(self) -> dict[str, float]:
        return {
            "audits": float(self._audits),
            "sampled": float(self._sampled),
            "effective_sample_rate": round(self._sampled / self._audits, 6) if self._audits else 0.0,
        }

    @staticmethod
    def _score(patterns: tuple[str, ...], text: str) -> tuple[float, list[str]]:
        hits = [p for p in patterns if re.search(p, text, flags=re.IGNORECASE)]
        if not hits:
            return 0.0, []
        return min(1.0, len(hits) / max(len(patterns), 1) + 0.25), hits

    def audit(self, response_id: str, text: str) -> list[StyleFlag]:
        if not self._should_audit(text):
            return []
        flags: list[StyleFlag] = []
        score, hits = self._score(SYCOPHANCY_PATTERNS, text)
        if score >= self.sycophancy_threshold:
            flags.append(StyleFlag("sycophancy", response_id, tuple(hits), score))
        score, hits = self._score(PERFORMATIVE_PATTERNS, text)
        if score >= self.performative_threshold:
            flags.append(StyleFlag("performative_depth", response_id, tuple(hits), score))
        return flags


@dataclass(frozen=True)
class HumanLikenessScore:
    """Offline proxy for human-like conversation quality (no LLM judge, no user scoring).

    Dimensions follow dialogue-quality literature: distinctness/repetition (Li et al. 2016),
    length appropriateness (BlenderBot, Roller et al. 2020), personalization usage
    (PersonaChat, Zhang et al. 2018), and sycophancy/performative penalty
    (Sharma et al. 2023). These are audit signals for the AI's output, never user scores.
    """

    distinct_n: float
    length_score: float
    personalization: float
    engagement: float
    penalty: float
    total: float
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "distinct_n": round(self.distinct_n, 4),
            "length_score": round(self.length_score, 4),
            "personalization": round(self.personalization, 4),
            "engagement": round(self.engagement, 4),
            "penalty": round(self.penalty, 4),
            "total": round(self.total, 4),
            "notes": list(self.notes),
        }


@dataclass
class HumanLikenessScorer:
    """Rule-based human-likeness proxy for generated replies."""

    ideal_min_words: int = 12
    ideal_max_words: int = 90
    persona_attributes: tuple[str, ...] = ()

    def score(
        self,
        text: str,
        *,
        persona_signals: list[dict[str, Any]] | None = None,
        query: str = "",
        previous: list[str] | None = None,
    ) -> HumanLikenessScore:
        from ..skills.diversity import DiversityGate
        from .quality import echo_rate, overlap_with_previous

        tokens = DiversityGate._tokens(text)
        notes: list[str] = []
        word_count = len(tokens)
        if word_count == 0:
            return HumanLikenessScore(0.0, 0.0, 0.0, 0.0, 1.0, 0.0, ("empty",))
        # distinct-n (order 3)
        trigrams = list(zip(tokens, tokens[1:], tokens[2:], strict=False)) if len(tokens) >= 3 else []
        distinct_n = len(set(trigrams)) / len(trigrams) if trigrams else 0.0
        # length fit: bell-shaped around [ideal_min_words, ideal_max_words]
        if self.ideal_min_words <= word_count <= self.ideal_max_words:
            length_score = 1.0
        elif word_count < self.ideal_min_words:
            length_score = max(0.0, word_count / self.ideal_min_words)
            notes.append("too_short")
        else:
            length_score = max(0.0, 1.0 - (word_count - self.ideal_max_words) / 200.0)
            notes.append("too_long")
        # personalization: how many known persona attributes are referenced
        attrs = set(self.persona_attributes)
        for sig in persona_signals or []:
            attr = sig.get("attribute") if isinstance(sig, dict) else None
            if attr:
                attrs.add(str(attr))
        lowered = text.lower()
        if attrs:
            used = sum(1 for attr in attrs if attr.lower().replace("_", " ") in lowered)
            personalization = used / len(attrs)
        else:
            personalization = 0.5  # unknown persona: neutral
        # engagement: question or concrete follow-up signals
        engagement = 1.0 if ("?" in text or "？" in text or any(k in lowered for k in ("what", "how", "why"))) else 0.5
        # penalty: sycophancy + performative patterns (reuse the auditor patterns)
        penalty = 0.0
        for patterns in (SYCOPHANCY_PATTERNS, PERFORMATIVE_PATTERNS):
            if any(re.search(p, text, flags=re.IGNORECASE) for p in patterns):
                penalty += 0.5
        penalty = min(1.0, penalty)
        echo = echo_rate(query, text) if query else 1.0
        overlap = overlap_with_previous(text, previous)
        if query and echo < 0.35:
            penalty += 0.25
            notes.append("off_topic_echo")
        if overlap > 0.6:
            penalty += 0.25
            notes.append("repeat_overlap")
        penalty = min(1.0, penalty)
        total = max(
            0.0,
            0.25 * distinct_n
            + 0.15 * length_score
            + 0.15 * personalization
            + 0.10 * engagement
            + 0.10 * echo
            + 0.10 * (1.0 - overlap)
            + 0.15
            - 0.40 * penalty,
        )
        if penalty > 0:
            notes.append("style_penalty")
        return HumanLikenessScore(distinct_n, length_score, personalization, engagement, penalty, total, tuple(notes))
