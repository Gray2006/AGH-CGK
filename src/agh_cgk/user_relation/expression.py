"""Finite, situation-specific expression policies; no learned executable prompts.

The cues are tentative descriptions of conversational context, not diagnoses or
claims about the assistant's feelings. Feedback trains bounded strategy weights.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from .intent import explicit_dialogue_intent
from .nuance import AffectiveReading, calm_correction, premature_celebration, read_affect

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
        "tension": "把两种感受放回对方说的具体处境，不猜原因。",
        "choice": "若对方求助，在承认两面之后给可选择的下一步。",
    },
}
EXPRESSION_KEYS = frozenset(f"{scene}.{key}" for scene, choices in _APPROACHES.items() for key in choices)
_SHORT_APPROACH = {
    "detail": "接具体细节。",
    "space": "留表达空间。",
    "effort": "回应实际努力。",
    "uncertainty": "接具体顾虑。",
    "next": "给低压力下一步。",
    "cause": "接具体不公。",
    "boundary": "给界限建议。",
    "load": "承认具体负担。",
    "choice": "给可选下一步。",
    "moment": "分享当下好事。",
    "turning": "接住转折。",
    "both": "承认两面。",
    "tension": "从具体处境说起。",
}


_CUES = {
    "anxiety": r"焦虑|紧张|担心|害怕|不安|心慌|慌了|睡不着|\b(?:anxious|nervous|worried|scared)\b",
    "hurt": r"难过|委屈|失落|失望|伤心|心酸|心里发酸|鼻子一酸|(?:心思|努力|付出)(?:却|都)?没人看见|"
    r"孤独|沮丧|\b(?:sad|disappointed|hurt|lonely)\b",
    "anger": r"生气|愤怒|气死|恼火|气愤|气得发抖|\b(?:angry|furious|frustrated)\b",
    "fatigue": r"好累|很累|疲惫|心累|累坏了|累得不想说话|精疲力尽|撑不住|\b(?:exhausted|drained|overwhelmed)\b",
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
    replaced: str = ""

    @property
    def key(self) -> str:
        value = f"{self.scene}.{self.approach}"
        return value if value in EXPRESSION_KEYS else ""

    def to_dict(self) -> dict[str, str]:
        return {"scene": self.scene, "approach": self.approach, "style": self.style}


def select_expression(
    text: str,
    move: str,
    *,
    scores: dict[str, int],
    rollbacks: dict[str, str] | None = None,
    recent: list[str],
    style: str = "natural",
    direct: bool = False,
    reading: AffectiveReading | None = None,
) -> ExpressionPlan:
    scene = reading.scene if reading and (reading.current or reading.intent != "normal") else expression_scene(text)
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
    replaced = ""
    if rollbacks and not help_requested and rollbacks.get(selected) in keys:
        replaced, selected = selected, rollbacks[selected]
    approach = selected.split(".", 1)[1]
    detailed = bool(reading and reading.detail_needed and reading.current)
    guide = _SHORT_APPROACH[approach] if detailed else _APPROACHES[scene][approach]
    if help_requested:
        guide += "先回答具体问题，建议用商量的语气，别让安慰挤掉答案。"
    if reading is None or not reading.current:
        guide += "用自然口语，别说教、别空泛安慰、别自称有人的经历。"
    elif not detailed:
        guide += "自然回应，不说教、不编造亲历。"
    if style == "gentle" and not detailed:
        guide += "语气柔和、有分寸，不用命令式句型。"
    return ExpressionPlan(scene, approach, style, guide, replaced)


# High-precision dismissive, blaming or command-like signals, not every direct
# word. Only applied to emotional turns. Factual/technical answers remain intact.
_BLUNT = re.compile(
    r"别太激动|别矫情|太敏感了|想开点|别想太多|不要想太多|这没什么(?:大不了)?|"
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


def listening_only(query: str) -> bool:
    """Use the same explicit-intent decision as the dialogue planner."""
    return explicit_dialogue_intent(query) == "listen"


_UNSOLICITED = re.compile(
    r"休息一下|慢慢来|首先|其次|最后|你(?:应该|需要|必须)|"
    r"你可以(?!(?:继续说|接着说|继续讲|慢慢说|说下去)(?:下去)?(?:[。，！？,.!?]|$))|建议你|保持积极|请记住|帮你分析|准备对策|考虑(?:与|去|做)|"
    r"休息一下.{0,8}(?:必要|重要)|必须休息|你应该休息|别太累了"
)
_MIMIC = re.compile(
    r"我感到(?:非常|很)?(?:高兴|兴奋|伤心)|我也(?:很|非常)?(?:紧张|生气|焦虑|害怕|平静)|我松了(?:一)?口气|"
    r"你开心.{0,6}我也开心.{0,8}紧张.{0,6}我也紧张"
)
_MOTIVE = re.compile(r"(?:同事|对方|他|她).{0,20}(?:出于嫉妒|故意针对|一定是嫉妒|不怀好意)")


# Narrow diagnostic: the user corrects a prior emotion attribution, not an ordinary factual question.
_CALM_COACHING = re.compile(
    r"^(?:那(?:真)?是)?(?:太好|太棒)了|换个角度看问题|积极的(?:想法|心态)|解决问题的方法|"
    r"建议你|你(?:可以|应该|需要|必须)|保持积极|找些新的目标"
)


def expression_issues(
    plan: ExpressionPlan, reply: str, *, query: str = "", reading: AffectiveReading | None = None
) -> tuple[str, ...]:
    if plan.style == "direct":
        return ()
    if plan.scene == "neutral" and not listening_only(query):
        if calm_correction(query, reading) and _CALM_COACHING.search(reply.strip()):
            return ("calm_overcoaching",)
        return ()
    result = []
    if premature_celebration(reply, query, reading):
        result.append("premature_celebration")
    if (
        plan.scene == "mixed"
        and re.search(r"你.{0,6}(?:开心|紧张|担心|难过|生气)(?:是因为|就是因为)", reply)
        and "因为" not in query
    ):
        result.append("invented_cause")
    if (reading or read_affect(query)).cause_cue == "unknown" and re.search(
        r"你(?:之所以)?[^，。！？]{0,9}(?:难过|紧张|焦虑|失落|委屈|担心|生气)[，, ]*"
        r"(?:可能|也许|其实|肯定|一定|大概|就)?是因为",
        reply,
    ):
        result.append("invented_cause")
    if _BLUNT.search(reply.strip()) or re.search("只能吐槽|不就是.{1,8}而已", reply):
        result.append("dismissive_or_commanding")
    if _GENERIC.fullmatch(reply.strip()) or re.search("失败是成功之母|每个人都会遇到困难|你放心，我会尽力帮你", reply):
        result.append("generic_reassurance")
    if listening_only(query) and _UNSOLICITED.search(reply):
        result.append("unsolicited_advice")
    if _MIMIC.search(reply):
        result.append("affect_mimic")
    if plan.scene == "mixed" and re.search("是积极的|是消极的|保持积极的心态|保持乐观", reply):
        result.append("generic_reassurance")
    if _MOTIVE.search(reply):
        result.append("unsupported_motive")
    if plan.scene in ("anxiety", "mixed") and re.search(r"(?:一定会|肯定会|应该会)(?:顺利|通过|成功|没事)", reply):
        result.append("unsupported_reassurance")
    return tuple(dict.fromkeys(result))


def safe_expression_retry(
    plan: ExpressionPlan, query: str, reply: str, move: str, *, reading: AffectiveReading | None = None
) -> bool:
    """Regenerate only expressive prose, never use style as a factual rewrite."""
    return bool(
        plan.key
        and not move.startswith("help.")
        and not _FACT.search(reply)
        and expression_issues(plan, reply, query=query, reading=reading)
        and len(reply) <= 120
    )


def acceptable_expression_replacement(candidate: str) -> bool:
    """No new fact-sensitive claims are admitted through an emotional style retry."""
    return bool(candidate.strip() and len(candidate) <= 180 and not _FACT.search(candidate))


_CAUSE_REPLIES = {
    "unknown": ("说不上来为什么也没关系，我在听。", "不用先把缘由理清楚，想到哪儿就说到哪儿吧。"),
    "waiting": ("还没等到回音，心里一直悬着吧。", "迟迟没个准信，这段时间确实难熬。"),
    "expectation_gap": ("原先有多期待，这一下就有多不好受吧。", "盼着的事落了空，一时很难缓过来。"),
    "effort_unseen": ("花了心思，却没人注意到，挺不是滋味的。", "出了力却没被看见，难怪你在意。"),
    "uncertainty_resolved": ("总算等到消息了，能松口气了。", "终于有个准信了，不用再悬着了。"),
}


_FALLBACK = {
    "anxiety": ("有些没把握的时候，不必逼自己马上安心。", "担心的事可以慢慢说，不用急着给它下结论。"),
    "hurt": ("这份感受不必急着收起来。", "不用现在就要求自己释然，先给这件事留点空间。"),
    "anger": ("可以先把让你不舒服的地方说清，不必急着决定怎么办。", "先让这件事被认真听见，不急着下判断。"),
    "fatigue": ("已经很累的时候，可以不用再催自己。", "不必现在又给自己增加一个要求。"),
    "joy": ("这份好消息值得好好享受一下。", "这样的进展，先留一点时间庆祝也不错。"),
    "relief": ("终于可以松一口气了，不妨让自己缓一缓。", "困难过去之后，能放松一点也是很重要的。"),
    "mixed": ("两种感受并存，也不必急着分出一个答案。", "两边都在心里，确实很难一句话讲清。"),
}


def expression_fallback(plan: ExpressionPlan, query: str, recent: list[str]) -> str:
    """Narrow non-factual fallback for failed, purely expressive replies.

    This is not a human-quality success and must be reported as a fallback.
    """
    if not re.search(r"[一-鿿]", query):
        return "There's room for what you're feeling; there is no need to rush to a conclusion."
    # Ground fallback in a small set of explicit, non-sensitive observations.
    # Never paste an unrestricted user substring into the assistant's voice.
    options = ()
    if not re.search(r"别人|朋友说|他觉得|她觉得|[「“]", query):
        reading = read_affect(query)
        if reading.completion_contrast and "joy" not in reading.current:
            options = ("事情做完了，心里却空落落的。", "到了终点，反倒有点空。")
        elif pair := reading.paired_expression():
            options = pair[1]
        elif reading.relation == "single" and reading.cause_cue in _CAUSE_REPLIES:
            options = _CAUSE_REPLIES[reading.cause_cue]
        elif plan.scene == "hurt" and re.search("准备了很久|付出很多|花了很久", query):
            options = ("准备了那么久，这个结果一时很难消化吧。",)
        elif plan.scene == "anger" and re.search("把我的.{1,6}说成[他她]的|抢了我的功劳", query):
            options = ("明明有你的付出，听到那样的说法，确实容易窝火。",)
        elif plan.scene == "fatigue" and "加班" in query:
            options = ("加班已经够累了，这会儿不用再想该怎么做。",)
        elif plan.scene == "mixed" and "开心" in query and "紧张" in query:
            options = ("开心归开心，心里那根弦可能还绷着。",)
        elif plan.scene == "relief" and re.search("交了|交上去|提交完", query):
            options = ("交出去的那一刻，总算能喘口气了。",)
    if len(options) < 2:
        options = options + _FALLBACK.get(plan.scene, ("可以先把这件事说下去，不必急着得出结论。",))
    # If every option has appeared, use the least recently used one.
    last_use = {text: index for index, text in enumerate(recent)}
    return min(options, key=lambda option: last_use.get(option, -1))


REPAIR_HINTS = {
    "dismissive_or_commanding": "先承认对方在意的事，不评价这种感受是否正确。",
    "generic_reassurance": "从消息中的一处细节说起，省去励志口号。",
    "unsolicited_advice": "只倾听，不布置任务或列步骤。",
    "affect_mimic": "回应对方的处境，不陈述自己的情绪。",
    "unsupported_motive": "保留不确定性，不猜测任何人的动机。",
    "unsupported_reassurance": "只谈已经发生的事，避免预测成败。",
    "invented_cause": "回应对方说出的感受，不替对方解释原因。",
    "premature_celebration": "先回应完成后空下来的反差，不要只庆祝。",
}
REPAIR_KEYS = frozenset(f"{scene}.{issue}" for scene in _APPROACHES for issue in REPAIR_HINTS)


def expression_context(plan, query, previous, counts, *, dynamic: bool = False):
    """Produce only fixed guidance. Never promote conversation text to system instructions."""
    if plan.style == "direct" or not re.search("[一-鿿]", query):
        return ""
    if requests_wording(query):
        return "直接写出对方能当面说的原话。用第一人称，别先承诺帮忙。"
    if not plan.key:
        return "先听，简短自然接话，别安排任务、建议或例行追问。" if listening_only(query) else ""
    hints = []
    if listening_only(query):
        hints.append("先听，回应事情本身，别给建议或解释对方的心理。")
    if previous and not dynamic:
        before = expression_scene(previous)
        if before in {"anger", "anxiety", "hurt", "fatigue"} and plan.scene in {"joy", "relief"}:
            hints.append("语气跟着这次转折放松下来，不翻旧账。")
        if before in {"relief", "joy"} and plan.scene in {"anxiety", "hurt"}:
            hints.append("把注意力转向眼下的新顾虑，不延续庆祝的语气。")
    if plan.scene == "mixed" and not dynamic:
        hints.append("允许不同感受同时出现，不编造背后的原因。")
    if plan.scene == "joy" and not dynamic:
        hints.append("停留在这件好事上，别转成对未来的要求。")
    if plan.scene == "anxiety" and not dynamic:
        hints.append("不要预测结果，尤其别说一定会成功。")
    for issue in sorted(REPAIR_HINTS, key=lambda i: -counts.get(f"{plan.scene}.{i}", 0)):
        if counts.get(f"{plan.scene}.{issue}", 0) >= 2:
            hints.append(REPAIR_HINTS[issue])
            break
    return "".join(hints)


def requests_wording(query):
    return bool(
        re.search(r"(?:帮我|给我|怎么|如何).{0,14}(?:开场|开口|措辞|一句可用的话|怎么说)", query)
        and not re.search(r"不想|不用|不要|先别|别给|翻译|原样", query)
    )


def empty_promise(query, reply):
    practical = bool(re.search(r"(?:给我|帮我想|告诉我|说说).{0,18}(?:方法|办法|方案|步骤|建议)", query))
    if practical and re.fullmatch(
        r"(?:好的[，,。]?)?我(?:可以|来|会|将)?(?:为你|帮你)?(?:提供|给出|想|准备).{0,15}(?:方法|办法|方案|步骤|建议)[。！!]*",
        reply.strip(),
    ):
        return True
    return requests_wording(query) and bool(
        re.fullmatch(
            r"(?:好的[，,。]?)?我(?:可以|来|会)?帮你(?:想|写|准备|组织|拟).{0,14}(?:开场白?|措辞|话|说法)[。！!]*",
            reply.strip(),
        )
    )


def nuance_context(query: str) -> str:
    """Additional distinct emotion guidance, without inventing a diagnosis or storing raw words."""
    text = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"', "", query)
    hints = {
        "regret": (r"后悔|愧疚|自责|内疚", "区分对行为的遗憾和对自我的否定；若求助，探索可以补救的部分。"),
        "gratitude": (r"感激|感谢|多亏|被帮助", "具体回应对方珍惜的帮助，不把感谢变成社交压力。"),
        "surprise": (r"惊喜|惊讶|没想到|意外", "给惊讶或惊喜留一点空间，不替对方确定是好事还是坏事。"),
        "loneliness": (r"孤独|孤单|没人理解|没人说话", "回应孤单感和想被理解的需要，不宣称只有助手能理解对方。"),
        "pride": (r"自豪|有成就感|为自己骄傲", "承认已经实现的具体进展，不过度吹捧。"),
        "envy": (r"羡慕|嫉妒", "可以承认比较带来的复杂感受，不评价人格或揣测他人。"),
    }
    out = []
    for pattern, hint in hints.values():
        for match in re.finditer(pattern, text):
            prefix = re.split(r"[，。！？；]|但是|不过", text[: match.start()])[-1]
            if _NEGATED.search(prefix) or (_THIRD_PARTY.search(prefix) and not _SELF.search(prefix)):
                continue
            out.append(hint)
            break
    return "".join(out[:2])
