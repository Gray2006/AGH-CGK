"""One local explicit request resolver shared by planning and expression diagnostics.

This is bounded lexical intent guidance, not a classifier or a claim about a
person's underlying state. Quoted examples are data, not current instructions.
"""

from __future__ import annotations

import re

_QUOTED = re.compile(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’|`[^`]*`')
_TRANSITION = r"但是|不过|而是|但现在|而现在|(?=现在(?:请|帮我|给我|给个|提供|告诉我|想|我想))"
_BOUNDARY = re.compile(r"[，。！？；,!?;\n]|" + _TRANSITION)
_LISTEN = re.compile(
    r"只(?:是)?想(?:说(?:说)?|聊(?:聊)?|吐槽|倾诉)|(?:先)?听我说|(?:先)?别(?:急着)?给(?:我)?建议|"
    r"(?:暂时)?不想听(?:建议|道理)|想倾诉|不用说教|不想急着(?:找|做|安排)"
)
_PRACTICAL = re.compile(
    r"(?:给我|给个|提供|告诉我)[^，。！？；,!?;\n]{0,14}(?:方法|办法|步骤|建议|方案|思路|示例)|"
    r"帮我(?:想|解决|处理|写|拟|找|分析|整理|看看|查|做|改|修|准备|翻译|解释|计划|列|给|设计|推荐)|"
    r"怎么(?:办|做|改|解决|处理|修|开始)|如何(?:开始|做|处理|解决|准备|应对)|具体办法|别只听|哪里看|想要建议"
)
_DECLINE = re.compile(
    r"(?:不要|不用|别|不必|不想(?:要|听)?|不需要|不希望)[^，。！？；,!?;\n]{0,5}(?:给我|给|提供|听)?"
    r"(?:任何|具体的?|一个)?(?:方法|办法|步骤|建议|方案|思路|示例)"
)
_NEGATED = re.compile(r"(?:不要|不用|别|不必|不想|不需要|不希望|不是|并非)(?:再|让你|请你|你|去|先|现在|急着){0,3}$")
_GENERIC_HELP = re.compile(r"怎么(?:办|做|改|解决|处理|修|开始)|帮我|给我.{0,6}(?:建议|方案)|想要建议|如何|为什么|排查")


def own_words(text: str) -> str:
    """Remove explicitly quoted material before interpreting dialogue intent."""
    return _QUOTED.sub("", text)


def _intent_events(text: str) -> list[str]:
    """Resolve the last explicit positive help request or listening/decline cue.

    Negated help does not become a positive help request, and a later affirmative
    request does not inherit the earlier listening restriction. Punctuation and
    contrast delimit local negation; general questions are handled separately.
    """
    # Mask quotes rather than joining both sides; a quoted request cannot cross
    # a clause into an affirmative action.
    masked = _QUOTED.sub(lambda match: " " * len(match[0]), text)
    result = []
    for clause in _BOUNDARY.split(masked):
        events = []
        declines = list(_DECLINE.finditer(clause))
        for match in _LISTEN.finditer(clause):
            prefix = clause[max(0, match.start() - 12) : match.start()]
            if not _NEGATED.search(prefix):
                events.append((match.start(), "listen"))
        events.extend((match.start(), "listen") for match in declines)
        for match in _PRACTICAL.finditer(clause):
            prefix = clause[max(0, match.start() - 12) : match.start()]
            if _NEGATED.search(prefix) or any(d.start() <= match.start() < d.end() for d in declines):
                continue
            events.append((match.start(), "help"))
        if events:
            # A matching decline wins on an exact tie.
            result.extend(event[1] for event in sorted(events, key=lambda event: (event[0], event[1] == "listen")))
    return result


def explicit_dialogue_intent(text: str) -> str | None:
    """The last explicit decision is the current one."""
    events = _intent_events(text)
    return events[-1] if events else None


def switched_intent(text: str, previous: str = "") -> str | None:
    """Explicit change in either direction, within or across turns."""
    events = _intent_events(text)
    if not events:
        return None
    target = events[-1]
    prior = explicit_dialogue_intent(previous)
    if any(event != target for event in events[:-1]) or (prior is not None and prior != target):
        return target
    return None


def practical_switch(text: str, previous: str = "") -> bool:
    return switched_intent(text, previous) == "help"


def listening_switch(text: str, previous: str = "") -> bool:
    return switched_intent(text, previous) == "listen"


# Only standalone control clauses may be omitted from *prior* turn context.
_CONTROL_PREFIX = re.compile(r"^(?:我|其实|现在|这次|暂时|还是|先){0,4}")
_CONTROL_TAIL = re.compile(r"(?:任何事情|任何事|一下|吧|就好)$")


def prior_user_context(text: str) -> str:
    """Keep previous factual/quoted text, remove only pure listening instructions.

    This is not a lossy summary of a user message. The current utterance is never
    filtered; this narrowly compacts a superseded prior request for handoffs.
    """
    masked = _QUOTED.sub(lambda match: " " * len(match[0]), text)
    spans = [(match.start(), match.end()) for match in re.finditer(r"[，。！？；,!?;\n]", masked)]
    kept = []
    start = 0
    for end, delimiter_end in [*spans, (len(text), len(text))]:
        clause = text[start:end].strip()
        core = _CONTROL_TAIL.sub("", _CONTROL_PREFIX.sub("", clause))
        if clause and (_QUOTED.search(clause) or not (_LISTEN.fullmatch(core) or _DECLINE.fullmatch(core))):
            kept.append(text[start:delimiter_end])
        start = delimiter_end
    return "".join(kept).strip()


def general_help(text: str) -> bool:
    """Fallback for other questions when no explicit conversation intent exists."""
    masked = _QUOTED.sub(lambda match: " " * len(match[0]), text)
    latest = re.split(_TRANSITION, masked)[-1]
    for clause in _BOUNDARY.split(latest):
        for match in _GENERIC_HELP.finditer(clause):
            prefix = clause[max(0, match.start() - 12) : match.start()]
            if not _NEGATED.search(prefix):
                return True
    return False
