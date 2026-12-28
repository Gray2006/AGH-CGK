"""Opt-in bounded factual outcomes independent of emotional appraisal.

Only fixed categories and explicit first-person fact statements are admitted.
Never persist free-form event details, names, dates, scores, or retrieved text.
"""

from __future__ import annotations

import re
from typing import Any

from .continuity import MILESTONE_TTL_MS
from .initiative import retracted_event_categories, unreliable_memory

TOPIC_LABELS = {"interview": "面试", "exam": "考试", "project": "项目", "creative": "作品"}
_OUTCOME_LABELS = {
    "passed": "通过了",
    "failed": "没有通过",
    "completed": "完成了",
    "selected": "被选中了",
    "not_selected": "没有被选中",
    "paused": "暂停了",
}
_ALLOWED: dict[str, frozenset[str]] = {
    "interview": frozenset({"passed", "failed"}),
    "exam": frozenset({"passed", "failed"}),
    "project": frozenset({"completed", "paused"}),
    "creative": frozenset({"selected", "not_selected", "completed"}),
}
_OUTCOME_PATTERNS = {
    "failed": r"(?:没(?:能|有)?通过|未通过|不及格|没合格|失败了)",
    "passed": r"(?:顺利通过了?|成功通过了?|通过了?|合格了|及格了)",
    "not_selected": r"(?:没有被选中|没被选中|未被选中)",
    "selected": r"(?:被选中(?:了)?|入选了)",
    "completed": r"(?:已经完成了?|完成了|做完了|交付了)",
    "paused": r"(?:暂时暂停了?|暂停了)",
}
_PRIVATE = re.compile(r"姓名|身份证|住址|账号|密码|手机号码|邮箱|https?://|@|\d{5}", re.I)
_UNCERTAIN = re.compile(r"如果|假如|假设|也许|可能|希望|预计|还不知道|不确定|是否|会不会|别人的|朋友说|听说|转述")
_QUOTE = re.compile(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’')


def _topic(text: str) -> str | None:
    found = [key for key, label in TOPIC_LABELS.items() if label in text]
    return found[0] if len(found) == 1 else None


def current_outcomes(data: dict[str, dict[str, Any]], now: int) -> dict[str, dict[str, Any]]:
    return {key: value.copy() for key, value in data.items() if 0 <= now - value["last_ms"] <= MILESTONE_TTL_MS}


def valid_outcomes(data: Any) -> bool:
    return (
        isinstance(data, dict)
        and len(data) <= len(TOPIC_LABELS)
        and all(
            key in TOPIC_LABELS
            and isinstance(value, dict)
            and set(value) == {"outcome", "last_ms"}
            and isinstance(value["outcome"], str)
            and value["outcome"] in _ALLOWED[key]
            and type(value["last_ms"]) is int
            and 0 <= value["last_ms"] <= 10**14
            for key, value in data.items()
        )
    )


def observe_outcome(data: dict[str, dict[str, Any]], text: str, now: int) -> dict[str, dict[str, Any]]:
    active = current_outcomes(data, now)
    retracted = retracted_event_categories(text)
    if retracted:
        for category in retracted:
            active.pop(category, None)
        return active
    if (
        unreliable_memory(text)
        or _PRIVATE.search(text)
        or _UNCERTAIN.search(text)
        or re.search(r"[？?]|不要记|别记|不用记|不想记", text)
    ):
        return active
    matches = set()
    topic = _topic(text)
    if topic is None:
        return active
    label = TOPIC_LABELS[topic]
    # Require explicit self-attribution and the category directly adjacent.
    # No verbs inferred from generic joy/sadness or indirect reports.
    for outcome in ("failed", "not_selected", "passed", "selected", "completed", "paused"):
        if outcome not in _ALLOWED[topic]:
            continue
        pattern = _OUTCOME_PATTERNS[outcome]
        if re.search(
            rf"(?:^|[，。；])我(?:的|这次|刚才|昨天|今天|上次|之前|这回|终于)*{label}(?:已经|顺利)?{pattern}(?=$|[，。！；!])",
            text,
        ) or (
            outcome == "completed" and re.search(rf"(?:^|[，。；])我(?:终于|已经)?完成了{label}(?=$|[，。！；!])", text)
        ):
            # An ambiguous correction within one message is never a new fact.
            if re.search(r"但(?:是)?|不过|其实|后来|改为|更正", text):
                return active
            matches.add(outcome)
    if len(matches) == 1:
        active[topic] = {"outcome": matches.pop(), "last_ms": now}
    return active


def asks_outcome_recall(text: str) -> str | None:
    if _PRIVATE.search(text) or re.search(r"不要|不用|别|翻译|引用|然后|顺便|另外|以及", text):
        return None
    topic = _topic(_QUOTE.sub("", text))
    if topic and re.fullmatch(
        rf"(?:你)?(?:还)?记得我(?:的|之前|上次|以前|那次)?{TOPIC_LABELS[topic]}(?:的)?(?:结果|结局|进展)(?:是什么|吗|怎么样)?[？?。]?",
        text.strip(),
    ):
        return topic
    return None


def outcome_reference(data: dict[str, dict[str, Any]], topic: str, now: int) -> dict[str, str] | None:
    value = current_outcomes(data, now).get(topic)
    if value:
        return {"topic": topic, "category": TOPIC_LABELS[topic], "outcome": _OUTCOME_LABELS[value["outcome"]]}
    return None
