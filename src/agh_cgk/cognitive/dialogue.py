"""Explicit host-selected direct memory path and limited dialogue guidance.

This is not a classifier for arbitrary user text. The host must provide a
verified query type, current subject, scope and context. A local result does
not authorize learning, external action or access to another speaker.
"""

import re
from dataclasses import dataclass

from ..runtime.budget import _identifier, _integer
from .lexicon import ScopedLexicon


@dataclass(frozen=True)
class LexicalQuery:
    scope: str
    speaker: str
    term: str
    contexts: tuple[str, ...]
    effective_ms: int
    known_ms: int

    def __post_init__(self):
        for field in (self.scope, self.speaker, self.term):
            _identifier(field)
        if type(self.contexts) is not tuple or len(self.contexts) > 16:
            raise ValueError("bounded context tuple required")
        for tag in self.contexts:
            _identifier(tag)
        _integer(self.effective_ms)
        _integer(self.known_ms)


@dataclass(frozen=True)
class LexicalAnswer:
    state: str
    text: str
    meaning: str | None
    sources: tuple[str, ...]
    model_calls: int = 0


def answer_lexical_query(lexicon: ScopedLexicon, query: LexicalQuery, *, authorized: bool, aliases=False):
    """Only for an explicit request for a personal term's meaning.

    No model fallback when scope/meaning is ambiguous: asking a short
    clarification is safer than guessing. This API makes no general
    conversation inference and must not replace the existing chat path.
    """
    if authorized is not True or type(query) is not LexicalQuery:
        raise PermissionError("verified host query required")
    if type(aliases) is not bool:
        raise ValueError("explicit alias route flag required")
    read = lexicon.resolve_with_aliases if aliases else lexicon.resolve
    result = read(
        query.scope,
        query.speaker,
        query.term,
        query.contexts,
        effective_ms=query.effective_ms,
        known_ms=query.known_ms,
    )
    state = result["state"]
    if state == "resolved":
        # Literal, not an instruction to a model; preserve the stored meaning.
        return LexicalAnswer(state, f"你说的这个词是指{result['meaning']}。", result["meaning"], result["sources"])
    if state == "ambiguous":
        return LexicalAnswer(state, "我还不确定你指的是哪种场景。能说具体一点吗？", None, ())
    return LexicalAnswer(state, "这个用法我还不确定。你是指什么？", None, ())


@dataclass(frozen=True)
class DialogueFrame:
    """Human-supplied role contract, not model-generated authority."""

    mode: str
    speaker: str
    addressee: str
    intent: str = "unresolved"
    emotion_owner: str | None = None
    expected_phrases: tuple[str, ...] = ()
    incompatible_phrases: tuple[str, ...] = ()
    direct_draft: bool = False

    def __post_init__(self):
        if self.mode not in ("reply", "draft") or self.intent not in (
            "listen",
            "advice",
            "celebrate",
            "discuss",
            "unresolved",
        ):
            raise ValueError("unknown frame")
        if type(self.direct_draft) is not bool or (self.direct_draft and self.mode != "draft"):
            raise ValueError("direct draft must be explicitly specified for draft mode")
        for value in (self.speaker, self.addressee):
            _identifier(value)
        if self.speaker == self.addressee:
            raise ValueError("distinct speakers required")
        if self.emotion_owner is not None:
            _identifier(self.emotion_owner)
        for phrases in (self.expected_phrases, self.incompatible_phrases):
            if type(phrases) is not tuple or len(phrases) > 12:
                raise ValueError("bounded phrase list required")
            for phrase in phrases:
                _identifier(phrase)


def compact_dialogue_hint(frame: DialogueFrame, *, authorized: bool):
    """Return only resource-cheap generic guidance; no hidden user text injected."""
    if authorized is not True or type(frame) is not DialogueFrame:
        raise PermissionError("verified role contract required")
    if frame.mode == "draft":
        role = "代写须保持用户指定的发言者视角，不把助手当发言者。"
    else:
        role = "回应中不要把别人的感受、经历或行动说成自己的。"
    if frame.mode == "reply" and frame.emotion_owner is None and frame.intent == "unresolved":
        return ""
    intents = {
        "listen": "先听和回应感受，不主动列建议。",
        "advice": "给针对当前需求的实际建议。",
        "celebrate": "自然分享喜悦，别夸张。",
        "discuss": "围绕具体事实交流。",
        "unresolved": "",
    }
    return role + intents[frame.intent]


def scoped_style_profile(frame: DialogueFrame, *, authorized: bool) -> str | None:
    """Candidate replacement for an existing generic style slot, never policy.

    The host supplies the current role/intent directly. No candidate profile
    adds a separate model call or modifies an unresolved conversation.
    """
    if authorized is not True or type(frame) is not DialogueFrame:
        raise PermissionError("verified current role and intent required")
    if frame.direct_draft:
        return "以用户身份写给对方的正文。保留行为主体和请求方向，不编造姓名、理由或事实。"
    if frame.mode != "reply":
        return None
    return {
        "listen": "自然地接住对方的感受，先听不提建议。不编造事实。",
        "advice": "回应当前实际需求，简洁给出可行建议，不编造事实。",
        "celebrate": "自然分享对方的喜悦，不夸张，不编造事实。",
        "discuss": "围绕当前具体事实简洁交流，不编造事实。",
        "unresolved": None,
    }[frame.intent]


def direct_draft_style(frame: DialogueFrame, *, authorized: bool) -> str | None:
    """Opt-in replacement for a host's generic style slot, not its system policy.

    Only an explicit send-ready contract selects this wording. Ordinary
    conversation receives None; the host keeps all existing instructions.
    The candidate is not a semantic validator and its quality must be measured.
    """
    if authorized is not True or type(frame) is not DialogueFrame:
        raise PermissionError("verified role contract required")
    if not frame.direct_draft:
        return None
    return "代用户写可直接发送的正文。简短自然，不编造未提供的事实。"


def check_draft_contract(frame: DialogueFrame, text: str, *, authorized: bool):
    """Narrow literal evidence checks; not semantic truth or naturalness."""
    if authorized is not True or type(frame) is not DialogueFrame:
        raise PermissionError("verified role contract required")
    if type(text) is not str:
        raise ValueError("text required")
    missing = tuple(p for p in frame.expected_phrases if p not in text)
    incompatible = tuple(p for p in frame.incompatible_phrases if p in text)
    # Only an explicitly send-ready contract rejects assistant-to-user
    # metanarration. A pronoun alone is never sufficient evidence of reversal.
    meta = bool(
        frame.direct_draft
        and re.match(
            r"^(?:你(?:可以|应该|需要|不妨)(?:对|向|给|告诉)|请.{1,20}(?:知道|了解|告知|转告)你"
            r"|(?:作为|身为)(?:AI|人工智能|语言模型|助手))",
            text.strip(),
            flags=re.IGNORECASE,
        )
    )
    return {
        "eligible": not missing and not incompatible and not meta,
        "missing": missing,
        "incompatible": incompatible,
        "meta_role": meta,
        "semantic_or_naturalness_verified": False,
    }


def lexical_context(lexicon: ScopedLexicon, query: LexicalQuery, *, authorized: bool):
    """Structured context for an authorized host; never emit other scopes' data."""
    result = answer_lexical_query(lexicon, query, authorized=authorized)
    if result.state != "resolved":
        return None
    return {"term": query.term, "meaning": result.meaning, "source_ids": result.sources}


def host_dialogue_hint(frame: DialogueFrame, *, authorized: bool, hidden_context_needed: bool):
    """Do not repeat an instruction already explicit in the user turn.

    The existing raw hint remains opt-in for controlled experiments. Quality
    and token gates must be passed before a host enables it for hidden context.
    """
    if authorized is not True or type(hidden_context_needed) is not bool or type(frame) is not DialogueFrame:
        raise PermissionError("explicit host routing decision required")
    return compact_dialogue_hint(frame, authorized=True) if hidden_context_needed else ""


def remove_unconfirmed_agenda(text, *, authorized: bool, no_agenda_supplied: bool):
    """Narrow draft repair for a host-confirmed 'no invented agenda' request.

    Remove whole agenda-claim sentences rather than invent replacements. If
    nothing remains, withhold the candidate instead of silently fabricating.
    No change to ordinary conversation or drafts with supplied agenda.
    """
    import re

    if authorized is not True or type(no_agenda_supplied) is not bool or type(text) is not str:
        raise PermissionError("explicit draft repair scope required")
    if not no_agenda_supplied:
        return {"text": text, "removed": 0, "withheld": False}
    chunks = re.split(r"(?<=[。！？!?\n])", text.strip())
    pattern = re.compile(
        r"^(?:今天|今日|本次|此次|接下来|现在)[，, ]*(?:我们)?(?:将|要|会|准备)?"
        r"(?:讨论|探讨|研究|审议|汇报|回顾|分享|交流).+"
        r"|^(?:(?:今天|今日|本次|此次)的?)?(?:会议|例会)(?:将|要|会|主要)?"
        r"(?:围绕|聚焦|讨论|审议|汇报).+"
    )
    kept = [c for c in chunks if not pattern.match(c.strip().strip('"“”'))]
    removed = len(chunks) - len(kept)
    revised = "".join(kept).strip()
    return {"text": revised, "removed": removed, "withheld": not revised}


def contextual_style_suffix(guidance, *, current_speaker: str, hidden_context_needed: bool, authorized: bool):
    """Opt-in minimal context only when the host verifies a current unmet need.

    Retain the host's existing style and instructions, not a replacement.
    A stale, unresolved, conflicting or already-stated preference adds nothing.
    Never emit inferred moods, personal evidence IDs or permission changes.
    """
    _identifier(current_speaker)
    if authorized is not True or type(hidden_context_needed) is not bool:
        raise PermissionError("explicit host context decision required")
    if not hidden_context_needed:
        return ""
    if guidance.get("owner") != current_speaker:
        raise PermissionError("context belongs to a different speaker")
    if guidance.get("state") != "resolved" or not guidance.get("evidence"):
        return ""
    return {
        "listen": "只回应感受，不给方案。",
        "advice": "给简短具体建议。",
        "celebrate": "分享对方的喜悦。",
        "discuss": "围绕当前事实交流。",
        "unresolved": "",
    }[guidance["intent"]]
