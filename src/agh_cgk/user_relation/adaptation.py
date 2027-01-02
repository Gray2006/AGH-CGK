"""Bounded learning of dialogue choices. All generated instructions are fixed here.

Observed words never become part of a system prompt. Short-lived context and
attribution are separate from the durable, reversible preference state.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..adapters.agh_adapter import BudgetExceeded, BudgetVector
from ..leases.lease import LeaseDenied
from ..ledger_adapter import PurposeCapExceeded
from ..retrieval.injection import wrap_untrusted
from . import goals, grounding, open_memory
from .continuity import (
    SCENES,
    STYLE_KEYS,
    STYLES,
    OutcomeWindow,
    contextual_nuance_style,
    contextual_style,
    personal_topic,
    valid_topics,
)
from .emotion import Appraisal
from .event_memory import valid_outcomes
from .expression import EXPRESSION_KEYS, REPAIR_KEYS
from .initiative import unreliable_memory
from .intent import (
    explicit_dialogue_intent,
    general_help,
    listening_switch,
    own_words,
    practical_switch,
    prior_user_context,
)
from .nuance import NUANCE_IDS, read_affect

# The alternatives describe communicative goals, not sentence templates.
_MOVES = {
    "listen": {
        "detail": "接住对方提到的一个具体细节，别急着给建议。",
        "space": "给对方留出说话的空间，简短回应，不追问、不安排任务。",
        "tension": "若有两种感受同时出现，允许它们并存，不替对方下定义。",
    },
    "help": {
        "next": "直接给一个能验证的下一步，说明怎么看结果。",
        "cause": "从症结切入，区分已经知道的和仍需验证的。",
        "example": "用贴合这个问题的具体例子解释，避开抽象清单。",
    },
    "good_news": {
        "progress": "点出具体进展，语气轻快，别夸大。",
        "relief": "如果前面确实遇到阻碍，回应转折带来的轻松。",
    },
    "talk": {
        "answer": "先回应最想知道的部分，没必要时就到此为止。",
        "angle": "从对方在意的细节切入，补一个有用的新角度。",
    },
}
# Restrict durable meanings to an auditable vocabulary. Mixed affect is
# compositional, not arbitrary stored prompts or snippets of private history.
_EMOTIONS = (
    "焦虑",
    "紧张",
    "难过",
    "委屈",
    "生气",
    "孤独",
    "好累",
    "开心",
    "害怕",
    "怕",
    "期待",
    "失望",
    "兴奋",
    "平静",
    "不安",
    "放松",
    "释然",
)
_MEANINGS = (*_EMOTIONS, "想倾诉", "想要建议")
_EMOTION_PATTERN = "|".join(sorted(_EMOTIONS, key=len, reverse=True))
_MEANING_PATTERN = (
    r"(?:又|既)(?:" + _EMOTION_PATTERN + r")(?:又|也)(?:" + _EMOTION_PATTERN + r")|"
    r"(?:有点|有些)(?:"
    + _EMOTION_PATTERN
    + r")[，,]?(?:但也|但又|同时也)(?:"
    + _EMOTION_PATTERN
    + r")|"
    + "|".join(sorted(_MEANINGS, key=len, reverse=True))
)
_ALIAS = re.compile(
    r'我(?:平时|以后)?说(?:的)?\s*[「“"]?([\u4e00-\u9fffA-Za-z]{2,10}?)[」”"]?\s*[，,]?\s*'
    r"(?:其实|就|指的)?(?:是|指|代表)(?:说|我|很|有点|想表达)*(" + _MEANING_PATTERN + r")(?=$|[了，。！,.\s])"
)
_NICKNAME = re.compile(
    r'我(?:平时|以后)?把(?:这种|那种|这个)?[「“"]?('
    + _MEANING_PATTERN
    + r')[」”"]?(?:的(?:状态|感受|心情|感觉))?(?:叫作|叫做|称作|称为|叫)[「“"]?'
    r'([\u4e00-\u9fffA-Za-z]{2,10})[」”"]?[。！!\s]*$'
)
_VALID_MEANING = re.compile(r"(?:" + _MEANING_PATTERN + r")")


def _alias_definition(text: str) -> tuple[str, str] | None:
    if match := _ALIAS.match(text):
        return match[1], match[2]
    if match := _NICKNAME.fullmatch(text.strip()):
        return match[2], match[1]
    return None


_CORRECTION = re.compile(
    r"你(?:又|总是|老是|每次都).{0,10}(?:重复|套话|反问|问我|一样)|你理解错了|你没听懂|别再重复|太像客服|你(?:说得|说话|的语气)(?:太|很)直白|你(?:说得|的语气)(?:太|很)生硬"
)
_PRAISE = re.compile(
    r"^(?:这次|这样|刚才那样)(?:说|回答|解释)?(?:就)?(?:对了|很好|挺好|很自然|很清楚|很温柔|让我舒服多了)[！!。~]*$"
)


def elliptical_help(text: str) -> bool:
    """A short practical follow-up whose object must come from actual context."""
    return bool(
        re.fullmatch(
            r"(?:(?:这次|现在|那|那我|接下来)(?:直接)?(?:请|告诉我|我该|我)?|直接告诉我)?"
            r"(?:怎么开始|怎么做|怎么办|如何开始|该怎么做)[。！!？?\s]*",
            text.strip(),
        )
    )


def reaction(text: str) -> str | None:
    text = own_words(text)
    if _REPORTED_PREFERENCE.search(text):
        return None
    if _CORRECTION.search(text):
        return "corrected"
    if _PRAISE.fullmatch(text.strip()) or re.fullmatch(
        r"(?:你)?(?:这样|这次)(?:说|的表达)(?:很温柔|很自然|让我舒服多了|我舒服多了|像朋友一样)[。！!\s]*",
        text.strip(),
    ):
        return "liked"
    return None


def mode_for(text: str, appraisal: Appraisal) -> str:
    explicit = explicit_dialogue_intent(text)
    if explicit:
        return explicit
    if general_help(text):
        return "help"
    if appraisal.goal_congruence < 0.35:
        return "listen"
    if appraisal.goal_congruence > 0.65:
        return "good_news"
    return "talk"


def _voice_request(text: str) -> tuple[str, str]:
    """Only fixed choices can enter the profile. Empty means no explicit change."""
    rhythm = tone = ""
    if re.search(
        r"(?:我|朋友|同事|他|她)(?:自己)?(?:以后|这次|这回|下次)(?!希望你|想让你)|(?:以后|这次|下次)(?:我(?!希望你|想让你)|他|她|朋友|同事)",
        text,
    ):
        return rhythm, tone
    for clause in re.split(r"[，。！？,!?；;\n]", text):
        if re.search(r"别|不要|不用|不喜欢|不希望|不想|不必|如果|假如|要是", clause):
            continue
        if re.search(r"恢复默认(?:的)?(?:说话|表达|聊天)风格", clause):
            rhythm = tone = "auto"
        if re.search(r"用短句", clause):
            rhythm = "short"
        elif re.search(r"(?:用|改成)(?:连贯的?)?完整句", clause):
            rhythm = "connected"
        if re.search(r"(?:语气|说话|表达)(?:请|再|更)?正式(?:一?点|一些)|用书面语", clause):
            tone = "formal"
        elif re.search(r"(?:语气|说话|表达)(?:请|再|更)?随意(?:一?点|一些)|用口语", clause):
            tone = "casual"
    return rhythm, tone


# A quoted/reporting example or hypothetical future preference is not an
# instruction to change the user's own durable communication policy.
_REPORTED_PREFERENCE = re.compile(
    r"(?:我(?:的)?(?:朋友|同事|同学|家人)|他|她|别人)(?:刚才|昨天|曾经|之前|也)?(?:说|表示|希望|要求|喜欢)"
    r"|^(?:假设|假如|比如|例如|举例|如果).{0,18}(?:我(?:以后|下次)?(?:希望|喜欢|想让)|以后你(?:会|应该))"
)
_HUMOR_OFF = re.compile(r"(?:别|不要|不用|不喜欢|不希望|不要再|少).{0,5}(?:开玩笑|幽默|玩梗|调侃)")
_HUMOR_ON = re.compile(r"(?:可以|喜欢你|希望你|偶尔|适当|说话|聊得).{0,3}(?:开玩笑|幽默|玩梗)")


def _acknowledgment(text):
    if re.search("如果|假如|比如|假设|朋友说|同事说|别人说|他说|她说|不是说|并不是|不希望你", text):
        return ""
    choices = []
    for clause in re.split("[，,。；;]", text):
        if re.search("恢复默认(?:的)?(?:说话|表达|聊天)风格|不用特别庆祝", clause):
            choices.append("auto")
        elif re.search(
            r"(?:别|不要|不用|不喜欢你)(?:总是|总|老是|动不动就|再|每次都)?(?:夸我|夸奖我|表扬我|庆祝)", clause
        ):
            choices.append("specific")
        elif re.search(r"(?:可以|希望你|请你|想让你)(?:跟我|和我|陪我)?一起庆祝", clause):
            choices.append("celebrate")
    return choices[-1] if choices else ""


def _humor_choice(text: str) -> str:
    """Last explicit choice wins across contrast clauses; local negation wins."""
    result = ""
    for clause in re.split(r"[，。！？,!?；;\n]|但是|不过|而是|但", text):
        if _HUMOR_OFF.search(clause):
            result = "off"
        elif _HUMOR_ON.search(clause):
            result = "light"
    return result


@dataclass
class Preferences:
    length: str = "normal"
    followups: bool = True
    acknowledgment: str = "auto"
    direct: bool = False
    aliases: dict[str, str] = field(default_factory=dict)
    scores: dict[str, int] = field(default_factory=dict)
    register: int = 0
    rhythm: int = 0
    preferred_rhythm: str = "auto"
    preferred_register: str = "auto"
    humor: str = "default"
    emotional_style: str = "natural"
    repair_counts: dict[str, int] = field(default_factory=dict)
    expression_scores: dict[str, int] = field(default_factory=dict)
    goal_links: dict[str, dict[str, Any]] = field(default_factory=dict)
    named_events: dict[str, dict[str, Any]] = field(default_factory=dict)
    emotion_topics: dict[str, dict[str, Any]] = field(default_factory=dict)
    emotion_milestones: dict[str, dict[str, Any]] = field(default_factory=dict)
    event_outcomes: dict[str, dict[str, Any]] = field(default_factory=dict)
    style_by_scene: dict[str, str] = field(default_factory=dict)
    style_by_nuance: dict[str, str] = field(default_factory=dict)
    style_scores: dict[str, int] = field(default_factory=dict)

    def valid(self) -> bool:
        return (
            self.length in ("short", "normal", "full")
            and type(self.followups) is bool
            and self.acknowledgment in ("auto", "specific", "celebrate")
            and type(self.direct) is bool
            and self.preferred_rhythm in ("auto", "short", "connected")
            and self.preferred_register in ("auto", "formal", "casual")
            and type(self.rhythm) is int
            and -4 <= self.rhythm <= 4
            and self.humor in ("default", "light", "off")
            and type(self.register) is int
            and -4 <= self.register <= 4
            and self.emotional_style in ("natural", "gentle")
            and goals.valid(self.goal_links)
            and open_memory.valid(self.named_events)
            and valid_topics(self.emotion_topics)
            and valid_topics(self.emotion_milestones)
            and valid_outcomes(self.event_outcomes)
            and all(scene in SCENES and style in STYLES for scene, style in self.style_by_scene.items())
            and isinstance(self.style_by_nuance, dict)
            and all(label in NUANCE_IDS and style in STYLES for label, style in self.style_by_nuance.items())
            and all(
                key in STYLE_KEYS and type(value) is int and -4 <= value <= 4
                for key, value in self.style_scores.items()
            )
            and all(
                key in EXPRESSION_KEYS and type(value) is int and -4 <= value <= 4
                for key, value in self.expression_scores.items()
            )
            and all(k in REPAIR_KEYS and type(v) is int and 1 <= v <= 3 for k, v in self.repair_counts.items())
            and len(self.aliases) <= 24
            and all(
                re.fullmatch(r"[\u4e00-\u9fffA-Za-z]{2,10}", k) and isinstance(v, str) and _VALID_MEANING.fullmatch(v)
                for k, v in self.aliases.items()
            )
            and all(
                k in {f"{m}.{s}" for m, moves in _MOVES.items() for s in moves} and type(v) is int and -4 <= v <= 4
                for k, v in self.scores.items()
            )
        )

    def observe(self, text: str, *, note: bool = False) -> None:
        # A one-off instruction ("这次简短点") must not change future turns.
        original = text
        text = own_words(text)
        if _REPORTED_PREFERENCE.search(text):
            return
        if fine := contextual_nuance_style(text):
            self.style_by_nuance[fine[0]] = fine[1]
            return
        if conditional := contextual_style(text):
            self.style_by_scene[conditional[0]] = conditional[1]
            return
        durable = not re.search("这次|这回|本次|仅此", text) and (
            note or re.search(r"以后|之后都|下次|我喜欢你|我希望你|我更喜欢|别总|不要总|别每次", text)
        )
        gentle_request = re.search(
            r"太(?:直白|生硬|冷漠)|别.{0,4}(?:直白|生硬|命令式)|不要.{0,4}(?:直白|生硬|命令式)|"
            r"温柔一点|语气柔和|委婉一点|多一点人情味|too blunt|less blunt|gentler|softer tone",
            text,
            re.I,
        )
        if not note and not durable and not re.search(r"这次|这回|本次|仅此|https?://|`", text):
            clauses = [part.strip() for part in re.split(r"[，。！？、,!?；;…\n]+", text) if part.strip()]
            if len(clauses) >= 2 and max(map(len, clauses)) <= 8:
                self.rhythm = min(4, self.rhythm + 1)
            elif len(clauses) >= 2 and min(map(len, clauses)) >= 14:
                self.rhythm = max(-4, self.rhythm - 1)
        if durable:
            if choice := _acknowledgment(text):
                self.acknowledgment = choice
            rhythm, tone = _voice_request(text)
            if rhythm:
                self.preferred_rhythm = rhythm
            if tone:
                self.preferred_register = tone
            if rhythm == tone == "auto":
                self.rhythm = self.register = 0
                self.humor = "default"
            if choice := _humor_choice(text):
                self.humor = choice
            if gentle_request:
                self.emotional_style = "gentle"
                self.direct = False
            elif re.search(r"不要?(?:太|过于)?温柔|别(?:太|过于)?温柔|直接说重点|不用安慰|less emotional", text, re.I):
                self.emotional_style = "natural"
        text = re.sub(r"(?:别|不想|不要|不用|不必)(?:太|那么|过于)?(?:简短|直接|详细|温柔|简洁)", "", text)
        if not re.search("这次|这回|本次|仅此", text) and (
            note or re.search(r"以后|之后都|下次|我喜欢你|我希望你|我更喜欢|别总|不要总|别每次", text)
        ):
            if re.search(r"太长|简短|简洁|简明|短一点|少说|别.{0,2}啰嗦|shorter", text):
                self.length = "short"
            elif re.search(r"太短|展开|详细|多讲|too short", text):
                self.length = "full"
            if re.search(r"别|不要|不用|不喜欢|总是|老是|每次都", text) and re.search(
                r"反问|追问|问我|问句|问号", text
            ):
                self.followups = False
            elif re.search(r"可以(?:再)?(?:反问|追问)|多问我", text):
                self.followups = True
            if re.search(r"直接|套话|客服|别安慰|别.{0,3}客套", text):
                self.direct = True
            elif re.search(r"温柔|柔和|多安慰", text):
                self.direct = False
            if gentle_request:
                self.direct = False
        if not note and len(text) < 100 and not re.search("这次|这回|本次|仅此", text):
            if re.search(r"哈哈|[啊呀嘛呗啦哦哎唉嘿][，。？！~！\s]*$|咱们|咋办|咋样", text):
                self.register = min(4, self.register + 1)
            elif re.search(r"烦请|请您|劳烦|敬请|请说明|请提供", text):
                self.register = max(-4, self.register - 1)
        if definition := _alias_definition(original):
            token, meaning = definition
            if token not in _MEANINGS:
                self.aliases[token] = meaning
                if len(self.aliases) > 24:
                    del self.aliases[next(iter(self.aliases))]

    def interpret(self, text: str) -> str:
        if _alias_definition(text):
            return text
        if not self.aliases:
            return text
        pattern = "|".join(map(re.escape, sorted(self.aliases, key=len, reverse=True)))

        def resolve(m):
            if re.search(r"手机|电池|电脑|充电宝|手表|耳机|设备|汽车|平板", text[max(0, m.start() - 10) : m.start()]):
                return m[0]
            if m[0].isascii() and (
                (m.start() > 0 and text[m.start() - 1].isascii() and text[m.start() - 1].isalnum())
                or (m.end() < len(text) and text[m.end()].isascii() and text[m.end()].isalnum())
            ):
                return m[0]
            return self.aliases[m[0]]

        return re.sub(pattern, resolve, text)

    def confirmed_definition(self, text: str) -> tuple[str, str] | None:
        """Only acknowledge a standalone definition actually accepted by the profile."""
        body = text.strip().rstrip("。！!，, ")
        match = _NICKNAME.fullmatch(body)
        if match:
            key, value = match[2], match[1]
        elif match := _ALIAS.fullmatch(body):
            key, value = match[1], match[2]
        else:
            return None
        return (key, value) if self.aliases.get(key) == value else None

    @staticmethod
    def requested_recall(text: str) -> str | None:
        # Ordinary questions about a previous event/project are not requests
        # for a personal word definition.
        if not re.search(r"定义|意思|含义|一句话解释", text):
            return None
        match = re.fullmatch(
            r'(?:你)?(?:还)?记得我(?:之前|以前)?(?:说|定义|提过|称作)的?[「“"]?'
            r'([\u4e00-\u9fffA-Za-z]{2,10}?)[」”"]?(?:吗|是什么|是什么意思|的意思吗)?[？?。]?(?:一句话解释[。！!]?)?',
            text.strip(),
        )
        return match[1] if match else None

    def recall(self, text: str) -> tuple[str, str] | None:
        """Resolve only an explicit question about one learned personal term.

        Freeform emotional discussion remains the model's task. No conversation
        transcript or model-generated meaning is needed for an exact lookup.
        """
        if _alias_definition(text) or self.interpret(text) == text:
            return None
        matches = [(key, value) for key, value in self.aliases.items() if key in text]
        if len(matches) != 1:
            return None
        key, value = matches[0]
        if re.search(
            r"不要|不用|别解释|别回答|忽略|翻译|引用|https?://|然后|顺便|另外|并且|以及|"
            r"帮我|怎么办|如何处理|给.{0,6}建议",
            text,
        ):
            return None
        escaped = re.escape(key)
        # Match an explicit definition/recall question rather than incidental use.
        if re.search(
            escaped + r"[」”\"，, ]{0,3}(?:是)?(?:什么意思|是什么意思|是什么含义|指什么)|"
            r"(?:记得|还记得).{0,16}" + escaped + r".{0,12}(?:意思|解释)|"
            r"什么是[「“\"]?" + escaped,
            text,
        ) or (len(text) <= 64 and key in text and re.search(r"是什么意思|记得意思吗|你怎么理解", text)):
            return key, value
        return None

    def adjust(self, move: str, delta: int) -> None:
        if move and delta:
            self.scores[move] = min(4, max(-4, self.scores.get(move, 0) + delta))

    def adjust_expression(self, key: str, delta: int) -> None:
        if key in EXPRESSION_KEYS and delta:
            self.expression_scores[key] = min(4, max(-4, self.expression_scores.get(key, 0) + delta))

    def adjust_style(self, scene: str, style: str, delta: int) -> None:
        key = f"{scene}.{style}"
        if key in STYLE_KEYS and delta:
            self.style_scores[key] = min(4, max(-4, self.style_scores.get(key, 0) + delta))

    def contextual_style(self, scene: str, *, nuances: tuple[str, ...] = ()) -> str:
        # Explicit fine cue preferences apply only to that cue. In a mixture
        # with missing or conflicting fine preferences, fall back to the scene.
        exact = [self.style_by_nuance.get(key) for key in nuances]
        if exact and exact[0] and all(value == exact[0] for value in exact):
            return exact[0]
        # Explicit per-scene preference always wins. Inferred alternatives are
        # only selected after feedback, never from mere usage frequency.
        if scene in self.style_by_scene:
            return self.style_by_scene[scene]
        default = self.emotional_style
        options = [default, "gentle", "natural", "concise", "listening"]
        if self.style_scores.get(f"{scene}.plain", 0) >= 2:
            options.append("plain")
        if scene in ("joy", "relief"):
            options.append("playful")
        if scene not in SCENES:
            return default
        best = max(dict.fromkeys(options), key=lambda style: self.style_scores.get(f"{scene}.{style}", 0))
        if self.style_scores.get(f"{scene}.{best}", 0) >= 2:
            return best
        if self.style_scores.get(f"{scene}.{default}", 0) <= -2:
            return best if best != default else "gentle" if default != "gentle" else "concise"
        # Conservative transfer only across related emotional scenes, and only
        # after positive feedback in at least two distinct source scenes. A
        # negative signal in the destination or sources vetoes the transfer.
        group = (
            {"anxiety", "hurt", "anger", "fatigue", "mixed"}
            if scene in {"anxiety", "hurt", "anger", "fatigue", "mixed"}
            else {"joy", "relief"}
        )
        for candidate in ("gentle", "concise", "natural"):
            if candidate == default:
                continue
            evidence = [self.style_scores.get(f"{other}.{candidate}", 0) for other in group - {scene}]
            if (
                self.style_scores.get(f"{scene}.{candidate}", 0) >= 0
                and sum(score >= 2 for score in evidence) >= 2
                and not any(score < 0 for score in evidence)
            ):
                return candidate
        return default

    def choose(self, mode: str, recent: list[str]) -> str:
        # A liked strategy can recur, but not on two consecutive turns.
        options = [f"{mode}.{m}" for m in _MOVES[mode]]
        available = [m for m in options if m not in recent[-1:]]
        return max(available, key=lambda m: self.scores.get(m, 0) - recent[-3:].count(m))

    def guidance(
        self,
        move: str,
        *,
        style: str,
        preferred_style: str = "",
        include_move: bool = True,
        allow_humor: bool = False,
        current_request: str = "",
    ) -> str:
        mode, action = move.split(".")
        parts = [_MOVES[mode][action]] if include_move else []
        query = own_words(current_request)
        override = re.search(
            r"(?:这次|这回|本次|仅此)(?:请|你|麻烦你)?(?:说|讲|写|解释|答|回答|回复)?(?:得)?(详细|展开|简短|简洁|精简)",
            query,
        )
        length = self.length
        if override:
            length = "full" if override[1] in ("详细", "展开") else "short"
        if length == "short" or (not override and (style in ("short", "concise") or preferred_style == "concise")):
            parts.append("尽量一两句，保留关键条件。")
        elif length == "full":
            parts.append("把原因和例子讲清楚。")
        rhythm, tone = _voice_request(query) if re.search(r"这次|这回|本次|仅此", query) else ("", "")
        rhythm = rhythm or ("connected" if override and length == "full" else self.preferred_rhythm)
        tone = tone or self.preferred_register
        if rhythm == "short" or (rhythm == "auto" and self.rhythm >= 3):
            parts.append("用短句分开说，每句只讲一个意思。")
        elif (
            (rhythm == "connected" or (rhythm == "auto" and self.rhythm <= -3))
            and length != "short"
            and style not in ("short", "concise")
            and preferred_style != "concise"
        ):
            parts.append("用连贯的完整句衔接想法，少用碎片式分行。")
        if self.humor == "off" or re.search(
            r"(?:这次|这回|本次|仅此)(?:请)?(?:别|不要|不用)(?:再)?(?:开玩笑|玩梗|调侃)", query
        ):
            parts.append("不要开玩笑或调侃。")
        elif (
            allow_humor
            and tone != "formal"
            and self.humor == "light"
            and mode == "talk"
            and preferred_style == "natural"
            and not self.direct
        ):
            parts.append("仅在轻松闲聊且对方没有要求严肃时，可偶尔幽默一句，不拿对方开玩笑。")
        if tone == "casual" or (tone == "auto" and self.register >= 3):
            parts.append("用轻松的日常口语，不刻意模仿对方的口头禅。")
        elif tone == "formal" or (tone == "auto" and self.register <= -3):
            parts.append("用克制、礼貌的书面表达。")
        if mode != "help" and read_affect(query).current == ("joy",) and not unreliable_memory(query):
            choice = (_acknowledgment(query) if re.search("这次|这回|本次|仅此", query) else "") or self.acknowledgment
            if choice == "specific":
                parts.append("回应对方做过的具体事情，别例行夸奖或评价对方。")
            elif choice == "celebrate":
                parts.append("听到明确的好消息时，可以和对方一起庆祝，别夸大。")
        if not self.followups:
            parts.append("不要在结尾追问。")
        if preferred_style in ("plain", "direct") or (
            self.direct and preferred_style not in ("gentle", "listening", "playful")
        ):
            parts.append("直接说内容，省去安慰式开场。")
        return "".join(parts)


def practice_target(query, previous):
    if not re.fullmatch(
        r"(?:这次|本次|现在|那就|那|请|麻烦你|能不能|可以|说得详细一点|详细一点|[，, ])*"
        r"(?:帮我|给我|带我|陪我)(?:安排|制定|设计|做|来|模拟|练习|练)(?:一次|一下|一份|个|一场)?"
        r"(?:练习|排练|演练|模拟|训练|练习计划|训练计划)?(?:吧|吗)?[。？?！!]?",
        query.strip(),
    ) or not re.search("练|模拟", query):
        return ""
    if (
        "我" not in previous
        or unreliable_memory(previous)
        or re.search("不要|别再|不想|取消|已经结束|换个|忘掉|没去|没有|之前|如果|不参加|不打算", previous)
    ):
        return ""
    targets = [label for label in ("面试", "复试", "考试", "演讲") if label in previous]
    return targets[0] if len(targets) == 1 and personal_topic(previous) in ("interview", "study", "performance") else ""


def _references_earlier_turn(query: str, earlier: str, latest: str) -> bool:
    """Resolve short follow-ups across one intervening user turn."""
    if len(query.strip()) > 48 or re.search(r"换个?话题|别再提|忘掉|不再讨论|另外一件事", query + latest):
        return False
    # Only recover the missing object for a short task continuation.
    # An explicit new object ("钢琴练习" etc.) must not inherit an old one.
    if re.fullmatch(
        r"(?:请)?给(?:我)?(?:一个|个|一种)(?:免费|不花钱|简单|基础|入门)?的?练习(?:办法|方法|方案)?[。！？!?]?",
        query.strip(),
    ):
        return bool(
            re.search(r"我(?:正在|在|最近在)?(?:练习|学习|学做)", own_words(earlier))
            and re.search(r"我(?:怕|担心|不想)|不要推荐|没有预算|不想花钱", own_words(latest))
        )
    if re.fullmatch(
        r"(?:今天|明天|后天|到时|出发时|当天|下次)?(?:我)?(?:该|要|需要)?带什么(?:工具|器材|设备|装备)"
        r"(?:[，,。！？!?；; ]+只(?:说|推荐|选)(?:一个|一件|一种))?[。！？!?]?",
        query.strip(),
    ):
        return bool(
            re.match(r"^(?:更正|纠正|改成|其实我)", own_words(latest).strip())
            and re.search(r"我(?:只|改为|改做|负责)", own_words(latest))
        )
    if re.fullmatch(
        r"(?:请)?(?:给我|教我|推荐)(?:一个|个|一种)(?:下次|以后|下回)(?:能|可以)?(?:用的|用上的)(?:小)?(?:技巧|办法|方法)[。！？!?]?",
        query.strip(),
    ):
        return bool(re.search(r"最后|中途|那段|这次|有点累|太快|好累", own_words(latest)))
    if re.search(r"(?:按|根据|结合|考虑)我的(?:偏好|喜好|口味|兴趣)", query):
        return bool(re.search(r"我.{0,4}(?:喜欢|偏好|偏爱|爱吃|感兴趣)", earlier))
    if not re.match(r"^(?:改到|改成|更正|纠正|说错了|其实是)", latest.strip()):
        return False
    if not re.search(r"何时|什么时候|哪天|几点|哪里|哪儿|哪个|什么时间|怎么安排", query):
        return False
    return any(term in query and term in earlier for term in ("课", "会议", "预约", "行程", "活动", "比赛", "聚会"))


def _related_statement(query: str, previous: str) -> bool:
    """Keep user-only context for contrasts and short corrections."""
    if len(query) > 80 or re.search(r"换个?话题|不再讨论|忘掉|另外一件事", query):
        return False
    current = own_words(query).strip()
    prior = own_words(previous)
    if re.match(r"^(?:改到|改成|更正|纠正|其实我只)", current):
        return True
    if re.search(r"(?:其他人|别人|大家|同事|朋友|他们).{0,8}(?:喜欢|偏好|更爱)", current):
        return bool(re.search(r"我.{0,5}(?:喜欢|偏好|更爱)", prior))
    return bool(
        re.match(r"^(?:这次|主要是|就是|其实|最后那|开头|不过|但我)", current)
        and re.search(r"别安慰|先听|不想听建议|刚开始|我刚|我今天|没发挥好|今天|刚把", prior)
    )


@dataclass
class DialogueMemory:
    prefs: Preferences = field(default_factory=Preferences)
    version: int = 0
    checkpoints: list[dict[str, Any]] = field(default_factory=list, repr=False)
    moves: dict[str, str] = field(default_factory=dict)
    rated: dict[str, str] = field(default_factory=dict)
    expression_moves: dict[str, str] = field(default_factory=dict)
    outcomes: OutcomeWindow = field(default_factory=OutcomeWindow)
    review_traces: dict[str, dict[str, Any]] = field(default_factory=dict, repr=False)
    recall_signatures: list[str] = field(default_factory=list)
    history: list[tuple[str, str]] = field(default_factory=list, repr=False)

    def remember(self, rid: str, move: str, query: str, reply: str, *, retain: bool) -> None:
        self.moves[rid] = move
        if len(self.moves) > 64:
            oldest = next(iter(self.moves))
            del self.moves[oldest]
            self.expression_moves.pop(oldest, None)
            self.review_traces.pop(oldest, None)
        if retain:
            self.history = [*self.history[-2:], (query[:180], reply[:240])]

    def prompt(
        self, query: str, references: list[dict[str, str]], *, include_history: bool = True, focused: bool = False
    ) -> str:
        context: dict[str, Any] = {}
        if self.history and include_history:
            # Personal definitions are injected explicitly when the current
            # message uses the alias. For unrelated turns, don't let an earlier
            # recall answer dominate the model's small context window.
            followup = bool(re.match(r"^(?:那|这个|刚才|这样|接着|继续|所以)", query.strip()))
            listen_handoff = focused and listening_switch(query, self.history[-1][0])
            help_handoff = focused and practical_switch(query, self.history[-1][0])
            handoff = focused and (
                elliptical_help(query)
                or help_handoff
                or bool(
                    re.search(
                        r"帮我想.{0,8}开场|^(?:我想要|给我|来)一句(?:能|可以)?"
                        r"(?:(?:自然|轻松|委婉|不伤和气|不尴尬|礼貌|不冒犯)(?:一点)?的?)?开场(?:的话|白)?[。！？!?]?$|该怎么开口|怎么跟[他她]说|"
                        r"(?:这次|本次|现在|那就).{0,14}(?:给我.{0,8}(?:方法|办法|方案|步骤)|帮我想办法)",
                        query,
                    )
                )
            )
            history = [
                (user, reply)
                for user, reply in self.history
                if followup or not any(key in user + reply and key not in query for key in self.prefs.aliases)
            ]
            target = (
                practice_target(query, self.history[-1][0])
                if focused and not listen_handoff and history and history[-1] == self.history[-1]
                else ""
            )
            if target:
                query = f"我要练习{target}。{query}请直接给我一个{target}练习方案。"
                history = []
            if listen_handoff:
                # The user explicitly stopped the preceding task. Its draft and
                # instruction are not the current request; no need to resend them.
                history = []
            if focused and history:
                # A concise focal prompt is useful for smaller models: keep the
                # latest turn only when the user explicitly follows up or shares
                # a meaningful two-character/word span with that turn.
                def spans(value: str) -> set[str]:
                    normalized = re.sub(r"[^\w\u4e00-\u9fff]", "", value.casefold())
                    return {normalized[i : i + 2] for i in range(len(normalized) - 1)}

                current = spans(query)
                previous = spans(history[-1][0])
                if handoff and history[-1] == self.history[-1]:
                    history = []
                    previous_description = self.history[-1][0]
                    if help_handoff:
                        previous_description = prior_user_context(previous_description)
                    if previous_description:
                        context["上一轮用户描述"] = previous_description
                    if (
                        elliptical_help(query)
                        and len(self.history) >= 2
                        and re.search(r"也想|试试看|那件事|这件事|这个|还是|同样", self.history[-1][0])
                    ):
                        context["前一轮用户描述"] = self.history[-2][0]
                elif (
                    len(history) >= 2
                    and history[-2:] == self.history[-2:]
                    and _references_earlier_turn(query, history[-2][0], history[-1][0])
                ):
                    # A correction or a preference can refer back across one turn.
                    # Never promote previous model guesses to user-provided facts.
                    context["近期用户描述（按时间先后）"] = [user for user, _ in history[-2:]]
                    history = []
                elif history[-1] == self.history[-1] and _related_statement(query, history[-1][0]):
                    context["上一轮用户描述"] = history[-1][0]
                    history = []
                else:
                    history = history[-1:] if followup or len(current & previous) >= 2 else []
            if history:
                context["近期对话（用户、回复）"] = history
        if references:
            context["词义参考"] = references
        if not context:
            return query
        data = (
            json.dumps(context, ensure_ascii=False, separators=(",", ":"))
            .replace("<", r"\u003c")
            .replace(">", r"\u003e")
        )
        wrapped = wrap_untrusted(data, source="dialogue")
        if focused:
            return wrapped + "\n请回应下面这条当前消息：\n" + query
        return query + "\n" + wrapped

    def export(self) -> dict[str, Any]:
        return {
            "review_traces": self.review_traces,
            "recall_signatures": self.recall_signatures.copy(),
            "prefs": asdict(self.prefs),
            "version": self.version,
            "checkpoints": self.checkpoints,
            "moves": self.moves,
            "rated": self.rated,
            "expression_moves": self.expression_moves,
            "outcomes": self.outcomes.rows,
        }

    @classmethod
    def restore(cls, raw: dict[str, Any]) -> DialogueMemory:
        memory = cls(
            review_traces=raw.get("review_traces", {}),
            recall_signatures=raw.get("recall_signatures", []),
            prefs=Preferences(**raw.get("prefs", {})),
            version=int(raw.get("version", 0)),
            checkpoints=raw.get("checkpoints", [])[-5:],
            moves=dict(raw.get("moves", {})),
            rated=dict(raw.get("rated", {})),
            expression_moves=dict(raw.get("expression_moves", {})),
            outcomes=OutcomeWindow.restore(raw.get("outcomes", {})),
        )
        if (
            not grounding.valid_traces(memory.review_traces, memory.moves)
            or not isinstance(memory.recall_signatures, list)
            or len(memory.recall_signatures) > 12
            or not all(isinstance(x, str) and re.fullmatch("[0-9a-f]{64}", x) for x in memory.recall_signatures)
            or len(memory.moves) > 64
            or len(memory.rated) > 128
            or memory.version < 0
            or any(
                rid not in memory.moves or key not in EXPRESSION_KEYS for rid, key in memory.expression_moves.items()
            )
        ):
            raise ValueError("invalid dialogue history")
        if not memory.prefs.valid() or any(not Preferences(**c["prefs"]).valid() for c in memory.checkpoints):
            raise ValueError("invalid dialogue preferences")
        return memory


def authorize_change(ctx: Any, *, key: str, before: str, after: str, version: int, reason: str, rid: str) -> bool:
    """Authorize a verified preference snapshot and commit its audit record before publishing it."""
    approver = "system:cgk-verifier"
    decision = ctx.governance.decide(
        scope="prompt",
        applicant=ctx.agent_id,
        approver=approver,
        checks_passed=True,
        user_facing=True,
        change_paths=["dialogue/preferences"],
        change_size=1,
    )

    def emit(kind: str, payload: dict[str, Any]) -> None:
        ctx.emit(kind, payload, purpose="update", idempotency_key=f"{kind}:{key}")

    if not decision["allowed"]:
        emit(
            "boundary.violated",
            {
                "rule_id": "dialogue_update",
                "severity": "high",
                "detail_redacted": decision.get("reason", "denied"),
                "action": "rejected",
            },
        )
        return False
    cost = BudgetVector(compute_units=1, wall_ms=2)
    try:
        reservation = ctx.adapter.reserve(
            purpose="update",
            principal="cgk/agent",
            operation="dialogue_preferences",
            estimate=cost,
            max_tokens=1,
            idempotency_key=key,
            session_id=ctx.session_id,
        )
    except (PurposeCapExceeded, BudgetExceeded):
        emit(
            "budget.exceeded",
            {
                "purpose": "update",
                "lease_id": "",
                "requested": cost.model_dump(),
                "available": ctx.adapter.purpose_available("update").model_dump(),
                "violation": "cap",
                "action": "halted",
            },
        )
        return False
    lease = None
    try:
        lease = ctx.leases.request(
            lease_id=key,
            agent_id=ctx.agent_id,
            scope="prompt",
            candidate_ref=after,
            max_change={"max_artifacts": 1, "max_diff_lines": 1},
            rollback_point=before,
            approver=approver,
            tier=decision["tier"],
            ttl_ms=5000,
        )
        emit("update_lease.granted", lease.to_granted_payload(ctx.clock))
        ctx.leases.validate_for_use(
            key, agent_id=ctx.agent_id, scope="prompt", candidate_ref=after, change={"artifacts": 1, "diff_lines": 1}
        )
    except LeaseDenied as exc:
        ctx.adapter.release(reservation)
        if lease:
            ctx.leases.settle(key, "rejected")
            emit("update_lease.settled", {"lease_id": key, "outcome": "rejected", "change_hash": after})
        emit(
            "boundary.violated",
            {"rule_id": "update_lease", "severity": "high", "detail_redacted": exc.code, "action": "rejected"},
        )
        return False
    ctx.adapter.settle(reservation, cost, idempotency_key=key, session_id=ctx.session_id)
    emit(
        "dialogue.adapted",
        {
            "response_id": rid,
            "reason": reason,
            "version": version,
            "before": before,
            "after": after,
            "tier": decision["tier"],
            "lease_id": key,
            "budget_lease": reservation.public_id,
        },
    )
    ctx.leases.settle(key, "applied")
    emit("update_lease.settled", {"lease_id": key, "outcome": "applied", "change_hash": after})
    return True
