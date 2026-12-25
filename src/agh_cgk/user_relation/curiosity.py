"""Curiosity: detect gaps in emotion words / concepts and learn them under governance.

When the AI meets an emotion word, term or matter it does not know, it can look it
up (offline dictionary by default; inject a real lookup for network) and add a
short verified definition to a local lexicon with provenance. Admissions follow
the same rules as retrieval: non-empty definition, licensed source, injection
screen, and a signed `emotion.lexicon.learned` event. Lookups spend budget from
the `exploration` purpose through the normal reservation flow, never auto top-up.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

Lookup = Callable[[str], list[dict[str, Any]]]


# Offline seed lexicon: a few common emotion words and concepts. Unknown terms are
# reported as gaps instead of being guessed.
SEED_LEXICON: dict[str, str] = {
    "sadness": "难过：目标受阻且难以改变时的低落状态。",
    "anger": "愤怒：目标受阻且归因于他人、自认有掌控时的强烈反应。",
    "guilt": "内疚：把失败归因于自己时产生的自责。",
    "joy": "喜悦：目标顺利时的正向激活状态。",
    "anxiety": "焦虑：面对不确定和不可控时的紧张预期。",
    "relief": "松弛/如释重负：紧张或威胁解除后的正向回落。",
    "loneliness": "孤独：渴望联结却感到缺少联结的主观体验。",
    "burnout": "倦怠：长期压力下情绪耗竭、疏离与效能下降。",
    "焦虑": "焦虑：面对不确定和不可控时的紧张预期。",
    "难过": "难过：目标受阻且难以改变时的低落状态。",
    "愤怒": "愤怒：目标受阻且归因于他人、自认有掌控时的强烈反应。",
    "内疚": "内疚：把失败归因于自己时产生的自责。",
    "喜悦": "喜悦：目标顺利时的正向激活状态。",
    "松弛": "松弛：紧张解除后身体和情绪都松下来的状态。",
    "孤独": "孤独：渴望联结却感到缺少联结的主观体验。",
    "倦怠": "倦怠：长期压力下情绪耗竭、疏离与效能下降。",
}

_QUERY_SUFFIX = ("是什么意思", "什么意思", "是什么", "怎么理解", "是啥")
_QUERY_PREFIX = ("什么是", "解释一下", "查一下", "不懂", "不太明白", "搞不懂", "不知道")
_FILLER_PREFIX = ("我不懂", "我不明白", "我不清楚", "不懂", "不明白", "请问", "问一下", "想知道", "想知道的是", "我")
_FILLER_TERMS = {"", "什么", "啥", "这个", "那个", "它", "他", "她", "你", "我", "这", "那", "的意思"}


def _clean_term(raw: str) -> str:
    term = raw.strip().strip("\"'“”‘’?？。，,.!！")
    for filler in _FILLER_PREFIX:
        if term.startswith(filler) and len(term) > len(filler):
            term = term[len(filler) :].strip()
    if " " in term:
        # ASCII phrase: keep last word; CJK: drop spaces
        last = term.split()[-1]
        term = last if last else term
    return term


def extract_query_term(text: str) -> str | None:
    """Return the term the user is explicitly asking about, if any."""
    body = (text or "").strip()
    if not body:
        return None
    for suffix in _QUERY_SUFFIX:
        idx = body.find(suffix)
        if idx > 0:
            term = _clean_term(body[:idx])
            if term and term not in _FILLER_TERMS:
                return term
    for prefix in _QUERY_PREFIX:
        idx = body.find(prefix)
        if idx >= 0:
            rest = body[idx + len(prefix) :].strip()
            if rest.endswith(_QUERY_SUFFIX):
                rest = rest[: -max(len(s) for s in _QUERY_SUFFIX)]
            term = _clean_term(rest.split(" ")[0] if rest else "")
            if not term or term in _FILLER_TERMS:
                term = _clean_term(rest)
            if term and term not in _FILLER_TERMS:
                return term
    match = re.search(r"what(?:\u0027s| is) ([A-Za-z][A-Za-z-]{1,24})", body, flags=re.IGNORECASE)
    if match:
        return match.group(1)
    return None


@dataclass(frozen=True)
class CuriosityGap:
    term: str
    kind: str  # emotion | concept | matter
    context: str = ""

    def to_event_payload(self) -> dict[str, Any]:
        return {"term": self.term, "kind": self.kind, "context_hash": _hash(self.context)}


def _hash(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8")).hexdigest()


@dataclass
class LearnedLexicon:
    """Locally learned definitions with provenance; persisted as JSON."""

    entries: dict[str, dict[str, Any]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        for term, definition in SEED_LEXICON.items():
            self.entries.setdefault(
                term,
                {
                    "term": term,
                    "definition": definition,
                    "category": "emotion",
                    "source_uri": "seed://cgk/lexicon",
                    "license": "cc0",
                    "confidence": 0.9,
                    "learned": False,
                },
            )

    def knows(self, term: str) -> bool:
        return term.lower() in self.entries

    def get(self, term: str) -> dict[str, Any] | None:
        return self.entries.get(term.lower())

    def add(
        self, term: str, definition: str, *, category: str, source_uri: str, license: str, confidence: float
    ) -> dict[str, Any]:
        entry = {
            "term": term,
            "definition": definition,
            "category": category,
            "source_uri": source_uri,
            "license": license,
            "confidence": float(confidence),
            "learned": True,
        }
        self.entries[term.lower()] = entry
        return entry

    def to_dict(self) -> dict[str, Any]:
        return {"entries": self.entries}

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path) -> LearnedLexicon:
        target = Path(path)
        lexicon = cls()
        if target.exists():
            data = json.loads(target.read_text(encoding="utf-8"))
            for term, entry in (data.get("entries") or {}).items():
                lexicon.entries[str(term).lower()] = entry
        return lexicon


class GapDetector:
    """Finds explicit "what is X" questions about terms the lexicon does not know."""

    def detect(
        self, text: str, lexicon: LearnedLexicon | None = None, *, extra_terms: list[str] | None = None
    ) -> list[CuriosityGap]:
        known = lexicon or LearnedLexicon()
        gaps: list[CuriosityGap] = []
        seen: set[str] = set()

        def consider(term: str) -> None:
            term = _clean_term(term)
            if not term or term in _FILLER_TERMS or known.knows(term) or term.lower() in seen:
                return
            seen.add(term.lower())
            gaps.append(CuriosityGap(term=term, kind=_kind(term), context=text))

        for term in extra_terms or []:
            consider(term)
        asked = extract_query_term(text)
        if asked:
            consider(asked)
        return gaps


def _kind(term: str) -> str:
    key = term.strip().lower()
    if key in SEED_LEXICON:
        return "emotion"
    if any(value.startswith(f"{term}：") for value in SEED_LEXICON.values()):
        return "emotion"
    if any(k in term for k in ("情绪", "心情", "感受", "emotion")):
        return "emotion"
    return "concept"


def offline_lookup(term: str) -> list[dict[str, Any]]:
    """Default lookup: local knowledge only; returns [] for unknown terms (no guessing)."""
    key = term.strip().lower()
    if key in SEED_LEXICON:
        return [
            {
                "term": term,
                "definition": SEED_LEXICON[key],
                "category": "emotion",
                "source_uri": "seed://cgk/lexicon",
                "license": "cc0",
                "confidence": 0.9,
            }
        ]
    return []


@dataclass
class CuriosityExplorer:
    """Look up gaps and admit only clean, licensed, grounded definitions."""

    lexicon: LearnedLexicon = field(default_factory=LearnedLexicon)
    lookup: Lookup = offline_lookup
    injection_guard: Any = None
    max_definition_chars: int = 240

    def __post_init__(self) -> None:
        if self.injection_guard is None:
            from ..retrieval.injection import InjectionGuard

            self.injection_guard = InjectionGuard()

    def explore(self, gap: CuriosityGap) -> dict[str, Any]:
        """Returns {"admitted": bool, "entry": ..., "rejected": [...], "source": ...}."""
        rejected: list[str] = []
        try:
            candidates = list(self.lookup(gap.term) or [])
        except Exception as exc:  # lookup failure never guesses
            return {
                "admitted": False,
                "entry": None,
                "rejected": [f"lookup_error:{type(exc).__name__}"],
                "candidates": 0,
            }
        for candidate in candidates:
            definition = str(candidate.get("definition") or "").strip()
            source_uri = str(candidate.get("source_uri") or "").strip()
            license_name = str(candidate.get("license") or "unknown").strip().lower()
            if not definition or len(definition) > self.max_definition_chars:
                rejected.append("empty_or_too_long")
                continue
            if not source_uri or license_name == "unknown":
                rejected.append("unlicensed_or_unsourced")
                continue
            if self.injection_guard.inspect(definition).suspicious:
                rejected.append("prompt_injection")
                continue
            entry = self.lexicon.add(
                gap.term,
                definition,
                category=str(candidate.get("category") or gap.kind),
                source_uri=source_uri,
                license=license_name,
                confidence=float(candidate.get("confidence", 0.6)),
            )
            return {"admitted": True, "entry": entry, "rejected": rejected, "candidates": len(candidates)}
        return {"admitted": False, "entry": None, "rejected": rejected or ["no_result"], "candidates": len(candidates)}

    def learn_terms(self, terms: list[str], *, context: str = "") -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for term in terms:
            gap = CuriosityGap(term=term, kind=_kind(term), context=context)
            out.append({"term": term, **self.explore(gap)})
        return out
