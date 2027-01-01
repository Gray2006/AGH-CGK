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
from difflib import SequenceMatcher
from typing import Any

from .intent import explicit_dialogue_intent, own_words
from .native_quality import NativeQualityBackend, QualityBackendStatus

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


def parrots_user(query: str, reply: str) -> bool:
    """Detect near-verbatim copying, separate from useful topical overlap.

    Short greetings and brief acknowledgements are deliberately excluded.
    This is a conservative lexical diagnostic, not semantic quality scoring.
    """

    def normalize(text: str) -> str:
        # A first/second-person swap is often a mechanical restatement.
        return re.sub(r"[^\w\u4e00-\u9fff]", "", text.casefold()).replace("我", "人").replace("你", "人")

    q, a = normalize(query), normalize(reply)
    if len(q) < 10 or len(a) < 10:
        return False
    if not re.search(r"[\u4e00-\u9fff]", query) and len(query.split()) < 4:
        return False
    if min(len(q), len(a)) / max(len(q), len(a)) < 0.90:
        return False
    return q == a or (max(len(q), len(a)) <= 1200 and SequenceMatcher(None, q, a, autojunk=False).ratio() >= 0.94)


_ROLE_CLAIM = re.compile(
    r"我(?:也|同样|曾经|亲身)?经历过|我(?:刚刚|刚|也|昨天|今天)(?:吃完|吃了|参加了?面试|去散步|上班|下班)|"
    r"我(?:昨天|今天|刚刚|刚|也|上次|这次)?(?:的)?(?:面试|考试).{0,8}(?:没通过|未能通过|通过了|失败了|顺利通过)|"
    r"我们都是人|我也是[，,]终于可以放下心来|我(?:真是|也)?(?:太|很|非常)开心了[！!。]?$|"
    r"\b(?:i(?:'ve| have) experienced (?:the same|that)|i also (?:had dinner|went to an interview)|we are all human)\b",
    re.I,
)
_DRAFT_INTENT = re.compile(
    r"帮我.{0,14}(?:写|拟|道歉|翻译|措辞)|(?:给我|写|拟).{0,14}(?:开场|一句|文案|台词|道歉|怎么说)|角色扮演|假设你是|原样|照抄|逐字|translate|draft|roleplay",
    re.I,
)


def role_confusion(query: str, reply: str) -> bool:
    """Detect high-precision fabricated personal experience; protect requested drafts."""
    if _DRAFT_INTENT.search(query) or re.search(r"(?:请|帮我|给我).{0,8}(?:复述|重复)", query):
        return False
    if _ROLE_CLAIM.search(reply):
        return True
    # Do not let the user’s first-person statement become the assistant’s own biography.
    candidates = [part.strip() for part in re.split(r"[，。！？；]", query)]
    return any(
        len(part) >= 8 and part.startswith(("我", "我的")) and reply.strip().startswith(part) for part in candidates
    )


def copies_context_scaffold(reply: str) -> bool:
    """Recognize framework metadata accidentally reproduced as an answer."""
    return bool(
        re.search(
            r"</?untrusted_data\b|(?:近期|最近)对话[（(]用户[、,]回复[）)]|"
            r"(?m:^\s*[\"']?(?:词义参考|本人的意思|用户用语)[\"']?\s*[:：])|"
            r"<\|(?:im_start|im_end|system)\|>",
            reply,
            re.I,
        )
    )


# Soft diagnostic only: require an explicit, current, standalone listening
# clause AND a clearly directive opening in the delivered response. Reported,
# quoted, hypothetical and contradictory instructions are intentionally skipped.
_LISTENING_CLAUSE = re.compile(
    r"^(?:(?:我|今天|今晚|这次|这回|现在|暂时|目前|此刻)){0,4}"
    r"(?:只(?:是)?想(?:说说|聊聊|吐槽|倾诉)|(?:先)?听我说(?:就好|就行)?|"
    r"(?:请)?(?:不要|不用|别|不需要|不想听)(?:再|先|急着)?(?:给我|给|提供)?(?:任何)?建议)"
    r"(?:吧|就好|就行|一下)?$"
)
_DIRECTIVE_CLAUSE = re.compile(
    r"^(?:(?:或许|也许|其实|不如|那就|不妨|建议|可以|你可以|你不妨)){0,1}"
    r"(?:可以考虑|建议你|不妨先|试着|试试把|"
    r"你(?:应该|最好|可以(?!不|放心|安心|慢慢|继续|接着|说|讲|聊|先别|先不|先说|先讲|先聊)))"
)
_LISTENING_WARNING = "intent_advice: possible unsolicited advice after explicit listening request"
_CLAUSE = re.compile(r"[，,。！？；.!?;\n]+|不过|但是|而是")
_REPORTED_OR_HYPOTHETICAL = re.compile(
    r"(?:如果|假如|假设|倘若|比如|举例|剧本|台词|复述|引用|翻译|"
    r"(?:朋友|同事|家人|他|她|他们|别人|对方|医生|老师)(?:刚刚|之前|昨天)?(?:说|问|要求|希望|提到|表示|告诉我|提醒|转述))"
)


def possible_unwanted_advice(query: str, reply: str) -> bool:
    """Conservative Chinese lexical warning; not a semantic classifier."""
    if _DRAFT_INTENT.search(query) or _REPORTED_OR_HYPOTHETICAL.search(query):
        return False
    if explicit_dialogue_intent(query) != "listen":
        return False
    if not any(_LISTENING_CLAUSE.fullmatch(p.strip()) for p in _CLAUSE.split(own_words(query))):
        return False
    for part in _CLAUSE.split(own_words(reply)):
        part = part.strip()
        if _DIRECTIVE_CLAUSE.search(part):
            return True
    return False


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


_FRAMES = {
    "contrast": r"不是.{1,60}而是",
    "sequence": r"^(?:我们|你可以|可以|不妨)?先.{1,60}[，。]\s*再",
    "offer": r"如果你愿意.{1,40}(?:可以|帮你)",
    "reflection": r"^(?:听起来|听上去|看起来|我能感受到|我能理解)",
    "validation": r"^.{1,24}(?:很正常|可以理解|并不容易)[，。]",
    "listing": r"首先.{1,80}其次",
}


def repetition(reply: str, recent: list[str]) -> list[str]:
    """Look at syntax and sentence edges as well as literal content."""
    if len(reply.strip()) < 6 and reply.strip() and recent[-2:].count(reply.strip()) >= 2:
        return ["short_repeat"]
    if not recent or len(reply.strip()) < 6:
        return []
    reasons = []
    if overlap_with_previous(reply.lower(), [r.lower() for r in recent]) > 0.72:
        reasons.append("content")
    for name, pattern in _FRAMES.items():
        if re.search(pattern, reply) and any(re.search(pattern, old) for old in recent[-2:]):
            reasons.append(name)
    if any(reply[:6] == old[:6] for old in recent[-3:]):
        reasons.append("opening")
    if reply.endswith(("?", "？")) and any(reply[-6:] == old[-6:] for old in recent[-3:]):
        reasons.append("closing")
    return reasons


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
    lexical_backend: NativeQualityBackend | None = field(default=None, kw_only=True, repr=False, compare=False)
    _last_lexical_status: QualityBackendStatus | None = field(default=None, init=False, repr=False, compare=False)
    _recent_replies: list[str] = field(default_factory=list, init=False, repr=False)
    _recent_openers: list[str] = field(default_factory=list, init=False, repr=False)

    @property
    def lexical_backend_status(self) -> QualityBackendStatus | None:
        """Latest explicit backend attempt; None means the baseline path."""
        return self._last_lexical_status

    def repeats(self, reply: str) -> list[str]:
        return repetition(reply, self._recent_replies)

    def check(
        self, *, query: str, reply: str, previous: list[str] | None = None, remember: bool = True,
        listen_advice_warning: bool = False
    ) -> QualityReport:
        warnings: list[str] = []
        metrics = None
        self._last_lexical_status = None
        if self.lexical_backend is not None:
            prior = previous if previous is not None else self._recent_replies
            attempt = self.lexical_backend.measure(query, reply, prior)
            self._last_lexical_status = attempt.status
            metrics = attempt.metrics
        echo = metrics[0] if metrics is not None else (echo_rate(query, reply) if query else 1.0)
        if query and echo < self.min_echo:
            warnings.append("off_topic: reply barely touches the question content")
        parrot = parrots_user(query, reply)
        if parrot:
            warnings.append("parrot: reply copies the current user message")
        if copies_context_scaffold(reply):
            warnings.append("context_echo: reply copies internal context framing")
        recent = list(previous) if previous is not None else list(self._recent_replies)
        overlap = metrics[1] if metrics is not None else overlap_with_previous(reply, recent)
        if overlap > self.max_overlap:
            warnings.append(f"repeat: {overlap:.0%} overlap with a recent reply")
        frames = [name for name in repetition(reply, recent) if name != "content"]
        if frames:
            warnings.append("repeat_form: " + ", ".join(frames))
        length = len(reply.strip())
        if length > self.max_length:
            warnings.append(f"long: {length} chars")
        opener = reply.strip()[:1]
        openers = [*self._recent_openers, opener] if opener else list(self._recent_openers)
        if len(openers) >= 3:
            top = max(openers.count(o) for o in set(openers))
            concentration = top / len(openers)
            if opener and openers.count(opener) / len(openers) > self.max_opener_concentration:
                warnings.append(f"repetitive_opener: {opener!r} starts {concentration:.0%} of recent replies")
        else:
            concentration = 0.0
        if re.search(r"(?i)(as an ai|作为一个\s*ai|综上所述|首先[，,].*其次)", reply):
            warnings.append("ai_tell: stiff phrase survived")
        if listen_advice_warning and possible_unwanted_advice(query, reply):
            warnings.append(_LISTENING_WARNING)
        if remember and reply.strip():
            self._recent_replies.append(reply.strip()[:800])
            self._recent_replies = self._recent_replies[-6:]
            self._recent_openers.append(reply.strip()[:1])
            self._recent_openers = self._recent_openers[-8:]
        penalty = min(1.0, 0.25 * len(warnings))
        score = max(0.0, (0.5 * echo + 0.5 * (1.0 - overlap)) - penalty)
        if parrot:
            score = min(score, 0.25)
        return QualityReport(echo, overlap, length, round(concentration, 4), tuple(warnings), score)
