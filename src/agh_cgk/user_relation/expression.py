"""Finite, situation-specific expression policies; no learned executable prompts.

The cues are tentative descriptions of conversational context, not diagnoses or
claims about the assistant's feelings. Feedback trains bounded strategy weights.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# Different communicative approaches, not sample sentences for copying.
_APPROACHES = {
    "anxiety": {
        "uncertainty": "先回应对方具体在担心什么；避免保证结果一定好。",
        "space": "承认不确定感，让对方有表达空间；不用急着安排任务。",
        "next": "若对方求助，给一个低压力、可以选择的下一步。",
    },
    "hurt": {
        "detail": "回应造成失落或委屈的那个具体细节，而不是泛泛表示理解。",
        "space": "允许失落存在，不要求对方马上振作或换个想法。",
        "effort": "在有依据时认出对方投入的努力，不夸大、不评判。",
    },
    "anger": {
        "cause": "回应让对方生气的具体事情；不替对方判断他人动机。",
        "space": "让对方先把话说完，不训斥、不要求立即冷静。",
        "boundary": "若求助，建议表达界限的选择，不煽动对立。",
    },
    "fatigue": {
        "load": "承认具体负担，避免把疲惫归咎于对方不够努力。",
        "space": "给对方休息或表达的空间，不追加压力。",
        "choice": "若求助，给一个可选择、容易开始的动作。",
    },
    "joy": {
        "detail": "回应对方真正珍惜的进展，而非例行恭喜。",
        "effort": "有明确证据时指出努力或突破，避免夸张吹捧。",
        "moment": "陪对方分享好消息，不急着转移成新任务。",
    },
    "relief": {
        "turning": "回应压力解除的转折；不要把先前的困难抹掉。",
        "space": "回应终于可以放松的时刻，不追加新的要求。",
        "detail": "说到发生变化的具体事情，不替对方扩大结论。",
    },
    "mixed": {
        "both": "承认两种相反感受可以同时存在，别替对方选一边。",
        "tension": "联系用户明确提到的期待与顾虑，避免替用户下定义。",
        "choice": "若对方求助，在承认两面之后给可选择的下一步。",
    },
}
EXPRESSION_KEYS = frozenset(f"{scene}.{key}" for scene, choices in _APPROACHES.items() for key in choices)

_CUES = {
    "anxiety": r"焦虑|紧张|担心|害怕|不安|心慌|慌了|睡不着|\b(?:anxious|nervous|worried|scared)\b",
    "hurt": r"难过|委屈|失落|失望|伤心|心酸|孤独|沮丧|\b(?:sad|disappointed|hurt|lonely)\b",
    "anger": r"生气|愤怒|气死|恼火|气愤|\b(?:angry|furious|frustrated)\b",
    "fatigue": r"好累|很累|疲惫|心累|精疲力尽|撑不住|\b(?:exhausted|drained|overwhelmed)\b",
    "joy": r"开心|高兴|喜悦|兴奋|期待|太好了|终于.{0,8}(?:通过|成功|完成|做到)|\b(?:happy|excited|delighted)\b",
    "relief": r"松了(?:一)?口气|如释重负|终于.{0,8}(?:安心|放松|结束)|\b(?:relieved)\b",
}
_NEGATED = re.compile(r"(?:不是|没有|并不|不再|不怎么|不太|没|不|not\s+|no longer\s+)(?:很|特别|太|那么)?$", re.I)
_THIRD_PARTY = re.compile(r"(?:朋友|同事|家人|他|她|他们|同学|my friend|my colleague|he|she).{0,14}$", re.I)
_SELF = re.compile(r"我|自己|\bI\b|\bme\b|\bmy\b", re.I)
_CLAUSE = re.compile(r"[，。！？,!?；;\n]|但(?:是)?|不过|而现在|后来|现在")


def expression_scene(text: str) -> str:
    """Conservative local cues; skip quoted, definitional, negated or third-party feelings."""
    text = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’', "", text)
    if re.search(r"什么意思|是什么|什么是|定义|翻译|引用|\bwhat (?:is|does)\b", text, re.I):
        return "neutral"
    # An explicit contrast with a new present state supersedes an old one.
    parts = re.split(r"但现在|不过现在|现在已经|后来(?:我)?|而现在", text)
    if len(parts) > 1:
        text = parts[-1]
    scenes: set[str] = set()
    for clause in _CLAUSE.split(text):
        for scene, pattern in _CUES.items():
            for match in re.finditer(pattern, clause, re.I):
                before = clause[: match.start()]
                if _NEGATED.search(before):
                    continue
                third = _THIRD_PARTY.search(before)
                if third and not _SELF.search(before[third.start() :]):
                    continue
                scenes.add(scene)
    if len(scenes) > 1:
        return "mixed"
    return next(iter(scenes), "neutral")


@dataclass(frozen=True)
class ExpressionPlan:
    scene: str = "neutral"
    approach: str = "none"
    style: str = "natural"
    guidance: str = ""

    @property
    def key(self) -> str:
        value = f"{self.scene}.{self.approach}"
        return value if value in EXPRESSION_KEYS else ""

    def to_dict(self) -> dict[str, str]:
        return {"scene": self.scene, "approach": self.approach, "style": self.style}


def select_expression(
    text: str, move: str, *, scores: dict[str, int], recent: list[str], style: str = "natural", direct: bool = False
) -> ExpressionPlan:
    scene = expression_scene(text)
    if scene == "neutral":
        return ExpressionPlan()
    if direct:
        return ExpressionPlan(scene, "none", "direct", "按本轮要求直接回应，不添加空泛安慰；仍保持尊重。")
    choices = list(_APPROACHES[scene])
    # Don't optimize empathy by ignoring a request for a practical next step.
    help_requested = move.startswith("help.")
    if help_requested:
        preferred = {"anxiety": "next", "anger": "boundary", "fatigue": "choice", "mixed": "choice"}.get(scene)
        if preferred:
            choices = [preferred, *[x for x in choices if x != preferred]]
    else:
        choices = [x for x in choices if x not in ("next", "boundary", "choice")]
    keys = [f"{scene}.{key}" for key in choices]
    allowed = [key for key in keys if key != (recent[-1] if recent else "")] or keys
    selected = max(allowed, key=lambda key: scores.get(key, 0) - recent[-4:].count(key) + (1 if key == keys[0] else 0))
    approach = selected.split(".", 1)[1]
    guide = _APPROACHES[scene][approach]
    if help_requested:
        guide += "先回答具体问题，建议用商量的语气，别让安慰挤掉答案。"
    guide += "用自然口语，别说教、别空泛安慰、别自称有人的经历。"
    if style == "gentle":
        guide += "语气柔和、有分寸，不用命令式句型。"
    return ExpressionPlan(scene, approach, style, guide)


# High-precision dismissive, blaming or command-like signals, not every direct
# word. Only applied to emotional turns. Factual/technical answers remain intact.
_BLUNT = re.compile(
    r"别矫情|太敏感了|想开点|别想太多|不要想太多|这没什么(?:大不了)?|"
    r"不要感到(?:失落|难过|焦虑|紧张|生气)|"
    r"别灰心|不要气馁|不要过于激动|别(?:太|再)?(?:生气|紧张|难过|累)[，。！!？?]|"
    r"你(?:就|只)应该|你必须冷静|别(?:再)?(?:紧张|难过|生气)了?[。！!？?]?$|"
    r"你(?:的)?情绪(?:很)?正常[。！!？?]?$|"
    r"\b(?:get over it|stop being so sensitive|just calm down|it's not a big deal|"
    r"you must calm down|don't be sad)\b",
    re.I,
)
_GENERIC = re.compile(
    r"^(?:我理解你的感受|我懂你的感受|我很理解你|加油|继续加油|别担心|慢慢来|"
    r"相信自己|一切都会好起来的|你会没事的|我(?:很|非常)(?:担心|难过)|"
    r"i understand how you feel|you got this)[。！!,.\s]*$",
    re.I,
)
_FACT = re.compile(
    r"\d|周[一二三四五六日天]|星期|昨天|今天|明天|后天|下周|上午|下午|地址|金额|价格|日期|开会|"
    r"代码|函数|命令|必须遵守|安全|用药|急救|停止营业|账户|密码|https?://|"
    r"\b(?:usd|eur|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.I,
)


_LISTEN_ONLY = re.compile(r"只想(?:说说|聊聊|吐槽|倾诉)|先听我说|暂时不想听建议|不想听建议|不用说教|先别给建议")
_UNSOLICITED = re.compile(
    r"首先|其次|最后|你(?:可以|应该|需要|必须)|建议你|保持积极|请记住|帮你分析|准备对策|考虑(?:与|去|做)|"
    r"休息一下.{0,8}(?:必要|重要)|必须休息|你应该休息|别太累了"
)
_MIMIC = re.compile(
    r"我也(?:很|非常)?(?:紧张|生气|焦虑|害怕|平静)|我松了(?:一)?口气|"
    r"你开心.{0,6}我也开心.{0,8}紧张.{0,6}我也紧张"
)
_MOTIVE = re.compile(r"(?:同事|对方|他|她).{0,20}(?:出于嫉妒|故意针对|一定是嫉妒|不怀好意)")


def expression_issues(plan: ExpressionPlan, reply: str, *, query: str = "") -> tuple[str, ...]:
    if plan.style == "direct" or (plan.scene == "neutral" and not _LISTEN_ONLY.search(query)):
        return ()
    result = []
    if _BLUNT.search(reply.strip()):
        result.append("dismissive_or_commanding")
    if _GENERIC.fullmatch(reply.strip()):
        result.append("generic_reassurance")
    if _LISTEN_ONLY.search(query) and _UNSOLICITED.search(reply):
        result.append("unsolicited_advice")
    if _MIMIC.search(reply):
        result.append("affect_mimic")
    if _MOTIVE.search(reply):
        result.append("unsupported_motive")
    if plan.scene in ("anxiety", "mixed") and re.search(r"(?:一定会|肯定会|应该会)(?:顺利|通过|成功|没事)", reply):
        result.append("unsupported_reassurance")
    return tuple(result)


def safe_expression_retry(plan: ExpressionPlan, query: str, reply: str, move: str) -> bool:
    """Regenerate only expressive prose, never use style as a factual rewrite."""
    return bool(
        plan.key
        and not move.startswith("help.")
        and not _FACT.search(reply)
        and expression_issues(plan, reply, query=query)
        and len(reply) <= 120
    )


def acceptable_expression_replacement(candidate: str) -> bool:
    """No new fact-sensitive claims are admitted through an emotional style retry."""
    return bool(candidate.strip() and len(candidate) <= 180 and not _FACT.search(candidate))


_FALLBACK = {
    "anxiety": ("有些没把握的时候，不必逼自己马上安心。", "担心的事可以慢慢说，不用急着给它下结论。"),
    "hurt": ("这份感受不必急着收起来。", "不用现在就要求自己释然，先给这件事留点空间。"),
    "anger": ("可以先把让你不舒服的地方说清，不必急着决定怎么办。", "先让这件事被认真听见，不急着下判断。"),
    "fatigue": ("已经很累的时候，可以不用再催自己。", "不必现在又给自己增加一个要求。"),
    "joy": ("这份好消息值得好好享受一下。", "这样的进展，先留一点时间庆祝也不错。"),
    "relief": ("终于可以松一口气了，不妨让自己缓一缓。", "困难过去之后，能放松一点也是很重要的。"),
    "mixed": ("两种感受并存，也不必急着分出一个答案。", "有期待，也有顾虑，这两面都可以先留着。"),
}


def expression_fallback(plan: ExpressionPlan, query: str, recent: list[str]) -> str:
    """Narrow non-factual fallback for failed, purely expressive replies.

    This is not a human-quality success and must be reported as a fallback.
    """
    if not re.search(r"[一-鿿]", query):
        return "There's room for what you're feeling; there is no need to rush to a conclusion."
    options = _FALLBACK.get(plan.scene, ("可以先把这件事说下去，不必急着得出结论。",))
    return next((option for option in options if option not in recent[-4:]), options[-1])
