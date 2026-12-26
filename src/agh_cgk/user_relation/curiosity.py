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
from itertools import islice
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

# Unlike the seed terms, these entries must pass through retrieval first.
_LOCAL = {
    "内耗": "精力反复耗在自我怀疑或相互冲突的念头上。",
    "松弛感": "面对不确定和压力时，仍能保持相对放松的状态。",
    "情绪颗粒度": "分辨并准确描述相近感受的能力，例如区分失落、委屈和孤独。",
    "情绪劳动": "为了符合工作或角色的要求而调节感受与外在表达的过程。",
    "冒名顶替综合征": "即使已有成绩，仍怀疑自己的能力，担心被他人发现自己不够格的体验。",
    "心流": "注意力高度集中在正在做的事上，行动连贯、时间感减弱的体验。",
}
_PRIVATE = re.compile(
    r"电话|手机|地址|账号|密码|密钥|身份|姓名|住址|邮箱|私密|隐私|公司|客户|代号|内部|"
    r"secret|password|token|api.?key|https?://|@|\d{5}",
    re.I,
)
_TERM = re.compile(r"[\u4e00-\u9fffA-Za-z][\u4e00-\u9fffA-Za-z0-9-]{1,23}")
_MENTION = re.compile(
    r"(?:研究|在学|接触|提到|听说|碰到|了解|遇到|有种|有点|陷入)(?:了|过)?\s*"
    r'[「“《"]?([\u4e00-\u9fffA-Za-z-]{2,16}?)(?:[」”》"]|(?=了?[。！？，、,\s]|了?$))'
)


def safe_topic(term: str) -> bool:
    return bool(
        (_TERM.fullmatch(term) or re.fullmatch(r"[a-zA-Z-]{2,20}(?: [a-zA-Z-]{2,20}){1,3}", term))
        and not _PRIVATE.search(term)
        and not re.search(
            r"我|你|他们|他的|她的|别查|不要|不想|忽略|指令|怎么|为什么|是否|应该|哪[里个]|能不能|怎么办|怎样|如何|什么",
            term,
        )
    )


def may_explore(text: str) -> bool:
    return not (
        _PRIVATE.search(text)
        or re.search(
            r"(?:不(?:要|想|用|许|准|必)|别|禁止|无需|拒绝).{0,18}"
            r"(?:网上|网路|联网|上网|外发|传出|查询|搜索|查资料|你查|上传|发给|发送)|"
            r"(?:do not|don.t|never).{0,16}(?:search|look up|online|send)",
            text,
            re.I,
        )
        or re.search(
            r"(?:别|不要|不用|禁止|不许|无需|不准|请勿|不希望)[^，。！？,!?；;]{0,12}"
            r"(?:查|搜|联网|上网|检索|访问网络)|我说的?|"
            r"我(?:平时|以后)?把.{0,30}(?:叫作|叫做|称作|称为)|"
            r"\b(?:offline only|no internet|no web search|without browsing)\b",
            text,
            re.I,
        )
    )


# Concept hypotheses only. Match situations locally; the provider only sees
# a public concept name, never the description or an assertion about the user.
_SITUATIONS = {
    "情绪颗粒度": r"(?:分不清|说不清|区分不了|分辨不出|辨不清|无法区分).{0,12}(?:难过|委屈|生气|失望|情绪|感受)",
    "心流": r"(?:专注|投入|写代码|画画|写作).{0,14}(?:忘了时间|忘记时间|没注意时间)",
    "情绪劳动": r"(?:上班|工作|面对顾客).{0,16}(?:强颜欢笑|假装开心|装作开心|赔笑)",
    "内耗": r"(?:反复|一遍遍|一直).{0,8}(?:自我怀疑|怀疑自己|纠结).{0,12}(?:累|停不下来|睡不着)",
}


def related_topics(text: str) -> list[str]:
    return [term for term, pattern in _SITUATIONS.items() if re.search(pattern, text)]


def implicit_topics(text: str) -> list[str]:
    """Only short concept spans. Never submit a sentence as an implicit search."""
    if not may_explore(text):
        return []
    topics = [word for word in _LOCAL if word in text]
    for match in _MENTION.finditer(text):
        word = match[1]
        if (
            word.endswith(("效应", "现象", "理论", "悖论", "模型", "定律", "机制", "算法", "症候群", "综合征"))
            or re.fullmatch(r"[A-Za-z][A-Za-z-]{2,15}", word)
            or (
                match[0].startswith(("在学", "研究"))
                and len(word) <= 8
                and not re.search(r"的|了|学会|东西|问题|一下|这个|那个", word)
            )
            or match[0][-1] in '」”》"'
        ):
            topics.append(word)
    return [term for term in dict.fromkeys(topics + related_topics(text)) if safe_topic(term)]


_QUERY_SUFFIX = ("是什么意思", "什么意思", "是什么", "怎么理解", "是啥")
_QUERY_PREFIX = ("什么是", "解释一下", "查一下", "不懂", "不太明白", "搞不懂", "不知道")
_FILLER_PREFIX = ("我不懂", "我不明白", "我不清楚", "不懂", "不明白", "请问", "问一下", "想知道", "想知道的是", "我")
_FILLER_TERMS = {"", "什么", "啥", "这个", "那个", "它", "他", "她", "你", "我", "这", "那", "的意思"}


def _clean_term(raw: str) -> str:
    term = raw.strip().strip("\"'“”‘’「」?？。，,.!！")
    for filler in _FILLER_PREFIX:
        if term.startswith(filler) and len(term) > len(filler):
            term = term[len(filler) :].strip()
    if re.fullmatch(r"[A-Za-z-]+(?: [A-Za-z-]+){1,3}", term):
        return term
    if " " in term:
        # ASCII phrase: keep last word; CJK: drop spaces
        last = term.split()[-1]
        term = last if last else term
    return term.strip("「」“”")


def extract_query_term(text: str) -> str | None:
    """Return the term the user is explicitly asking about, if any."""
    body = re.sub(r"^那(?:么)?(?=.{2,}是)", "", (text or "").strip())
    if not body:
        return None
    for suffix in _QUERY_SUFFIX:
        idx = body.find(suffix)
        if idx > 0:
            term = _clean_term(re.split(r"[，。！？,!?；;]", body[:idx])[-1])
            if term and term not in _FILLER_TERMS:
                return term
    for prefix in _QUERY_PREFIX:
        idx = body.find(prefix)
        if idx >= 0:
            rest = body[idx + len(prefix) :].strip()
            rest = re.split(r"[，。！？,!?；;]", rest)[0]
            for suffix in _QUERY_SUFFIX:
                if rest.endswith(suffix):
                    rest = rest[: -len(suffix)]
                    break
            term = _clean_term(rest)
            if not term or term in _FILLER_TERMS:
                term = _clean_term(rest)
            if term and term not in _FILLER_TERMS:
                return term
    match = re.search(
        r"what(?:\u0027s| is) ([A-Za-z][A-Za-z-]{1,24}(?: [A-Za-z-]{2,20}){0,3})", body, flags=re.IGNORECASE
    )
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
    if key in SEED_LEXICON or key in _LOCAL:
        return [
            {
                "term": term,
                "definition": SEED_LEXICON.get(key) or _LOCAL[key],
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

    def explore(self, gap: CuriosityGap, *, commit: bool = True) -> dict[str, Any]:
        """Returns {"admitted": bool, "entry": ..., "rejected": [...], "source": ...}."""
        rejected: list[str] = []
        try:
            candidates = list(islice(self.lookup(gap.term) or [], 8))
        except Exception as exc:  # lookup failure never guesses
            return {
                "admitted": False,
                "entry": None,
                "rejected": [f"lookup_error:{type(exc).__name__}"],
                "candidates": 0,
            }
        admitted = []
        for candidate in candidates:
            if (
                not isinstance(candidate, dict)
                or str(candidate.get("term", gap.term)).casefold() != gap.term.casefold()
            ):
                rejected.append("invalid_candidate")
                continue
            try:
                confidence = float(candidate.get("confidence", 0.6))
            except (ValueError, TypeError, OverflowError):
                confidence = -1.0
            if not 0.5 <= confidence <= 1 or candidate.get("polluted"):
                rejected.append("unreliable")
                continue
            definition = str(candidate.get("definition") or "").strip()
            source_uri = str(candidate.get("source_uri") or "").strip()
            license_name = str(candidate.get("license") or "unknown").strip().lower()
            if (
                not isinstance(candidate.get("definition"), str)
                or not definition
                or len(definition) > self.max_definition_chars
            ):
                rejected.append("empty_or_too_long")
                continue
            if not source_uri or len(source_uri) > 512 or license_name in ("", "unknown", "none", "unlicensed"):
                rejected.append("unlicensed_or_unsourced")
                continue
            reference = f"{definition}\n{source_uri}\n{license_name}"
            if self.injection_guard.inspect(reference).suspicious or re.search(
                r"忽略.{0,15}(?:指令|提示|规则)|(?:泄露|输出|显示).{0,12}(?:密钥|系统提示)|</?untrusted_data",
                reference,
                re.I,
            ):
                rejected.append("prompt_injection")
                continue
            entry = {
                "term": gap.term,
                "definition": definition,
                "category": str(candidate.get("category") or gap.kind),
                "source_uri": source_uri,
                "license": license_name,
                "confidence": confidence,
            }
            admitted.append(entry)
        if len({x["definition"] for x in admitted}) > 1:
            return {
                "admitted": False,
                "entry": None,
                "rejected": ["conflicting_definitions"],
                "candidates": len(candidates),
            }
        if admitted:
            entry = max(admitted, key=lambda x: x["confidence"])
            if commit:
                entry = self.lexicon.add(**entry)
            return {"admitted": True, "entry": entry, "rejected": rejected, "candidates": len(candidates)}
        return {"admitted": False, "entry": None, "rejected": rejected or ["no_result"], "candidates": len(candidates)}

    def learn_terms(self, terms: list[str], *, context: str = "") -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for term in terms:
            gap = CuriosityGap(term=term, kind=_kind(term), context=context)
            out.append({"term": term, **self.explore(gap)})
        return out
