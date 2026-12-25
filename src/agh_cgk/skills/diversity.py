"""Linguistic diversity gate: entropy rate, unique trigrams, vocab, repetition, discourse moves."""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass, field


@dataclass(frozen=True)
class DiversityReport:
    entropy_rate: float
    unique_trigrams: float
    vocabulary: float
    repetition: float
    discourse_move_diversity: float
    passed: bool
    reasons: tuple[str, ...]
    distinct_n: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return {
            "entropy_rate": round(self.entropy_rate, 6),
            "unique_trigrams": round(self.unique_trigrams, 6),
            "vocabulary": round(self.vocabulary, 6),
            "repetition": round(self.repetition, 6),
            "discourse_move_diversity": round(self.discourse_move_diversity, 6),
            "distinct_n": round(self.distinct_n, 6),
        }


@dataclass
class DiversityGate:
    """Gate each candidate must pass before promotion.

    Results are cached by content hash so repeated verification of the same
    candidate (e.g. an async re-check) is O(1). Cache stats are observable via
    `cache_stats()`. Cache entries never change pass/fail thresholds.
    """

    min_entropy_rate: float = 0.5
    min_unique_trigrams: float = 0.5
    min_vocabulary: float = 0.3
    max_repetition: float = 0.35
    min_discourse_move_diversity: float = 0.0
    min_distinct_n: float = 0.0
    distinct_n_order: int = 3
    _cache: dict[str, DiversityReport] = field(default_factory=dict, init=False, repr=False)
    _cache_hits: int = field(default=0, init=False, repr=False)
    _cache_misses: int = field(default=0, init=False, repr=False)

    @staticmethod
    def _tokens(text: str) -> list[str]:
        lowered = text.lower()
        ascii_words = re.findall(r"[a-z0-9']+", lowered)
        cjk = [ch for ch in lowered if "\u4e00" <= ch <= "\u9fff"]
        tokens = ascii_words + cjk
        return tokens if tokens else ([lowered] if lowered.strip() else [])

    def check(self, candidate: str) -> DiversityReport:
        import hashlib

        key = hashlib.sha256(candidate.encode("utf-8")).hexdigest()
        cached = self._cache.get(key)
        if cached is not None:
            self._cache_hits += 1
            return cached
        self._cache_misses += 1
        report = self._compute(candidate)
        self._cache[key] = report
        return report

    def cache_stats(self) -> dict[str, int]:
        return {"hits": self._cache_hits, "misses": self._cache_misses, "entries": len(self._cache)}

    def _compute(self, candidate: str) -> DiversityReport:
        tokens = self._tokens(candidate)
        reasons: list[str] = []
        if len(tokens) < 3:
            return DiversityReport(0.0, 0.0, 0.0, 1.0, 0.0, False, ("too_short",), 0.0)
        counts = Counter(tokens)
        total = len(tokens)
        entropy = -sum((c / total) * math.log2(c / total) for c in counts.values())
        entropy_rate = entropy / math.log2(len(counts)) if len(counts) > 1 else 0.0
        trigrams = list(zip(tokens, tokens[1:], tokens[2:], strict=False))
        unique_trigrams = len(set(trigrams)) / len(trigrams) if trigrams else 0.0
        vocabulary = len(counts) / total
        repetition = max(counts.values()) / total
        # discourse moves approximated by structural markers (question, addition, contrast, concession, closing)
        markers = {"question": 0, "add": 0, "contrast": 0, "concede": 0, "punct": 0}
        for tok in tokens:
            if tok in ("what", "why", "how", "which", "when", "where") or tok in ("吗", "呢", "什么", "怎么"):
                markers["question"] += 1
            if tok in ("and", "also", "而且", "也", "另外"):
                markers["add"] += 1
            if tok in ("but", "however", "不过", "但是"):
                markers["contrast"] += 1
            if tok in ("though", "although", "虽然", "尽管"):
                markers["concede"] += 1
        if any(ch in candidate for ch in ".!?。！？"):
            markers["punct"] += 1
        move_diversity = sum(1 for v in markers.values() if v > 0) / len(markers)
        n_order = max(1, int(self.distinct_n_order))
        ngrams = (
            list(zip(*(tokens[shift:] for shift in range(n_order)), strict=False)) if len(tokens) >= n_order else []
        )
        distinct_n = len(set(ngrams)) / len(ngrams) if ngrams else 0.0
        if entropy_rate < self.min_entropy_rate:
            reasons.append("low_entropy_rate")
        if unique_trigrams < self.min_unique_trigrams:
            reasons.append("low_unique_trigrams")
        if vocabulary < self.min_vocabulary:
            reasons.append("low_vocabulary")
        if repetition > self.max_repetition:
            reasons.append("high_repetition")
        if move_diversity < self.min_discourse_move_diversity:
            reasons.append("low_discourse_move_diversity")
        if distinct_n < self.min_distinct_n:
            reasons.append("low_distinct_n")
        return DiversityReport(
            entropy_rate=entropy_rate,
            unique_trigrams=unique_trigrams,
            vocabulary=vocabulary,
            repetition=repetition,
            discourse_move_diversity=move_diversity,
            passed=not reasons,
            reasons=tuple(reasons),
            distinct_n=distinct_n,
        )
