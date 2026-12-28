"""Finite, ephemeral affective reading and phrase-shape guidance.

No classifier model, user text persistence, generated instructions, or claim to
know the user's inner state. Fine cues guide language; broad legacy categories
remain the only durable emotional memory and feedback keys.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

# label, coarse compatible scene, explicit cue, short communicative goal.
# These are not response examples or clinical labels.
_CUES = {
    "emptiness": (
        "hurt",
        r"空落落|空荡荡|心里(?:很|有点|突然)?空空的|说不出的空虚",
        "接住空落，不催找目标。",
    ),
    "regret": ("hurt", r"后悔|懊悔|遗憾|\bregret(?:ful)?\b", "区分遗憾与自我否定。"),
    "guilt": ("hurt", r"愧疚|内疚|自责|过意不去|\bguilty\b", "只谈具体责任，不全盘自责。"),
    "embarrassment": ("hurt", r"尴尬|难为情|羞愧|丢脸|\bembarrassed\b", "保留体面，不猜别人怎么想。"),
    "longing": (
        "hurt",
        r"思念|想念|舍不得|\bmiss(?:ing)?\s+(?:him|her|them)\b",
        "回应牵挂，不猜关系。",
    ),
    "loneliness": ("hurt", r"孤独|孤单|没人理解|没人说话|\blonely\b", "回应孤单，不诱导依赖。"),
    "disappointment": ("hurt", r"失望|失落|沮丧|\bdisappointed\b", "回应落差，别硬找好处。"),
    "hurt": ("hurt", r"委屈|伤心|难过|心酸|\b(?:sad|hurt)\b", "回应具体缘由，少讲道理。"),
    "envy": ("hurt", r"羡慕|嫉妒|\b(?:envious|jealous)\b", "承认比较，不评判人格。"),
    "touched": ("joy", r"感动|心里一暖|被触动|\btouched\b", "接住感动，不夸大关系。"),
    "gratitude": ("joy", r"感激|感谢|多亏|\bgrateful\b", "回应具体帮助，不加人情压力。"),
    "pride": ("joy", r"自豪|有成就感|为自己(?:感到)?骄傲|\bproud\b", "点出进展，不过度吹捧。"),
    "relief": (
        "relief",
        r"松了(?:一)?口气|如释重负|释然|欣慰|终于(?:可以|能)?(?:安心|放松)|\brelieved\b",
        "接住释然，不追加任务。",
    ),
    "anticipation": ("joy", r"期待|盼着|盼望|\blooking forward\b", "回应期待，不预言结果。"),
    "joy": ("joy", r"开心|高兴|喜悦|兴奋|\b(?:happy|excited|delighted)\b", "分享具体好事，别例行庆祝。"),
    "surprise": ("neutral", r"惊喜|惊讶|没想到|出乎意料|\bsurprised\b", "回应意外，不预判好坏。"),
    "anxiety": (
        "anxiety",
        r"焦虑|紧张|担心|害怕|不安|心慌|慌了|\b(?:anxious|nervous|worried|scared)\b",
        "回应顾虑，不保证结果。",
    ),
    "anger": (
        "anger",
        r"生气|愤怒|恼火|气愤|气得发抖|气死|\b(?:angry|furious)\b",
        "回应不公平，不猜动机。",
    ),
    "frustration": ("anger", r"挫败|烦躁|窝火|憋屈|\bfrustrated\b", "接住受阻，不归咎于人。"),
    "fatigue": (
        "fatigue",
        r"好累|很累|疲惫|心累|精疲力尽|撑不住|\b(?:exhausted|drained|overwhelmed)\b",
        "承认负担，少加要求。",
    ),
    "ambivalence": ("neutral", r"很矛盾|左右为难|五味杂陈|纠结|\btorn\b", "留出矛盾，不替人选择。"),
    "confusion": ("neutral", r"迷茫|困惑|不知所措|\b(?:confused|lost)\b", "保留困惑，不代做决定。"),
    "calm": (
        "neutral",
        r"(?:很|挺|比较|感觉|觉得|感到|心里)(?:很|挺|比较)?平静|平静下来|很安心|心安了|\b(?:calm|at ease)\b",
        "保持平和，不制造焦虑。",
    ),
}
PATTERNS = {key: re.compile(value[1], re.I) for key, value in _CUES.items()}
NUANCE_IDS = frozenset(_CUES)
_BASIC = frozenset(("hurt", "disappointment", "anxiety", "anger", "fatigue", "joy", "relief"))

_QUOTE = re.compile(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’|\x60[^\x60]*\x60')
_EXCLUDED = re.compile(
    r"什么意思|是什么|什么是|定义|翻译|引用|举例|例如|假设|假如|\b(?:what is|define|translate|hypothetical)\b", re.I
)
_PREF = re.compile(
    r"(?:以后|下次|每当).{0,55}(?:希望你|你可以|你别|请你|少给建议|先听我说|(?:不要|别)(?:太|那么|总是)?(?:温柔|直白|说|给|安慰)|温柔一点|幽默一点|自然一点)"
)
_NEGATED = re.compile(
    r"(?:不是|没有|并不|不再|不怎么|不太|不想|不觉得|没|不|not\s+|no longer\s+)(?:很|特别|太|那么)?$", re.I
)
_THIRD = re.compile(
    r"(?:我(?:的)?朋友|我(?:的)?同事|我(?:的)?家人|朋友|同事|家人|他|她|他们|同学|"
    r"\bmy friend\b|\bmy colleague\b|\bhe\b|\bshe\b).{0,14}$",
    re.I,
)
_SELF = re.compile(r"我(?!的?(?:朋友|同事|家人|同学))|自己|\bI\b|\bme\b", re.I)
_SPLIT = re.compile(r"[，。！？,!?；;\n]|但(?:是)?|不过|而现在|后来|现在")
_TRANSITION = re.compile(
    r"但现在|不过现在|可现在|而现在|现在却|现在只剩|现在反而|后来(?:我)?|可突然|却突然|\bbut now\b|\bnow I\b", re.I
)
_FOLLOWUP = re.compile(
    r"刚才|刚刚|前面|之前|这件事|那件事|反而|现在终于|总算|说完(?:了)?|只是想|还在|还是|\bjust now\b"
)
_COMPLETION = re.compile(r"终于.{0,12}(?:考过|通过|成功|完成|做到|结束|交了)|总算.{0,12}(?:完成|通过|考过|结束)")
_INTENSE = re.compile(
    r"特别|非常|太.{0,4}(?:开心|难过|紧张|生气|失落)|真的很|极其|精疲力尽|气得发抖|\b(?:very|extremely)\b", re.I
)
_SOFT = re.compile(r"有点|一点|些许|好像|似乎|说不上|\b(?:a bit|somewhat|maybe)\b", re.I)


# A pair may need a different response than two independent acknowledgements.
# Only use the pair for simultaneous first-person cues, never for a change of state.
_PAIRS = {
    frozenset(("pride", "emptiness")): (
        "肯定做成的事，也给空落留位置，别急着找新目标。",
        ("做到了，心里却也空了一块。那份自豪还在。", "有成就感，也会觉得空落。两边都是真的。"),
    ),
    frozenset(("relief", "guilt")): (
        "松口气与内疚可以并存，不替对方判定责任。",
        ("松了口气，心里又有些过意不去。", "那一口气松下来了，内疚却还在。"),
    ),
    frozenset(("joy", "longing")): (
        "分享喜悦，也轻轻接住牵挂，别猜关系。",
        ("开心是真的，那份牵挂也是真的。", "这份高兴里，还带着一点想念。"),
    ),
    frozenset(("anticipation", "anxiety")): (
        "把盼着的事和担心的事分开接，不预言结果。",
        ("盼着它来，心里又有点悬。", "期待归期待，紧张也在。"),
    ),
    frozenset(("anger", "hurt")): (
        "听见气愤里的委屈，不推断谁对谁错。",
        ("这件事让你生气，也让你难过。", "有火气，也有不好受的地方。"),
    ),
    frozenset(("joy", "envy")): (
        "允许开心和羡慕同时出现，别把比较说成人品问题。",
        ("开心和羡慕，原来可以一起冒出来。", "有羡慕，也有实实在在的高兴。"),
    ),
}


# Fixed appraisal cues only. An event mentioned nearby is not proof of a cause.
_CAUSE_HINTS = {
    "expectation_gap": "接住原先的期待与实际结果之间的落差，不说早该想到。",
    "waiting": "回应等待消息的不确定，不把沉默解读成拒绝。",
    "effort_unseen": "回应付出没有被看见的感受，不猜别人的动机。",
    "uncertainty_resolved": "接住消息落定后的放松，不假定结果是好消息。",
    "stated": "顺着对方自己说出的原因回应，不补心理分析。",
    "unknown": "接住当下的感受，允许暂时说不清，别追问或猜测原因。",
}


def _cause_cue(text: str, current: tuple[str, ...]) -> str:
    if (
        not current
        or not re.search("我", text)
        or re.search(r"如果|要是|假如|是不是|可能是|也许|[?？]|他|她|朋友|同事|家人", text)
    ):
        return ""
    if re.search(r"不是因为|并非因为|跟.{0,12}无关|不确定是不是", text):
        return ""
    for sentence in re.split(r"[。!！；;\n]", text):
        labels = set(_labels(sentence)) & set(current)
        if not labels or "我" not in sentence:
            continue
        uncertainty = re.search(
            r"(?:不知道|说不清(?:楚)?(?:是)?|说不上来)(?:为什么|为啥|怎么回事|原因)|不知为何", sentence
        )
        if uncertainty:
            # "不知道为什么灯没亮，心里担心" leaves the event unexplained,
            # not necessarily the emotion. Check the immediate complement.
            complement = re.split(r"[，,、]", sentence[uncertainty.end() :], maxsplit=1)[0].strip()
            if not complement or labels.intersection(_labels(complement)):
                return "unknown"
        if "relief" in labels and re.search(
            r"(?:终于|总算)(?:收到|等到|得知|有了).{0,10}(?:消息|答复|通知|结果|回复)", sentence
        ):
            return "uncertainty_resolved"
        if labels & {"disappointment", "hurt", "anger", "regret"}:
            if re.search(r"(?:原以为|本以为|以为|原本期待|本来盼着).{1,32}(?:结果|没想到|却|居然).{1,24}", sentence):
                return "expectation_gap"
            if re.search(r"(?:付出|努力|辛苦).{0,10}(?:没人看见|没人注意|没被看见|被忽略)", sentence):
                return "effort_unseen"
        if "anxiety" in labels and re.search(
            r"(?:一直|迟迟|至今|还)(?:没(?:有)?收到|等不到|没等到).{0,8}(?:消息|回复|答复|通知|结果|回音|回信)",
            sentence,
        ):
            return "waiting"
        if re.search(r"因为[^，,]{2,40}[，,](?:所以)?我|我.{0,14}是因为[^，,]{2,40}", sentence):
            return "stated"
    return ""


@dataclass(frozen=True)
class AffectiveReading:
    current: tuple[str, ...] = ()
    earlier: tuple[str, ...] = ()
    relation: str = "none"
    intensity: str = "unspecified"
    intent: str = "normal"
    completion_contrast: bool = False
    cause_cue: str = ""

    @property
    def scene(self) -> str:
        # Keep bounded legacy strategy categories. Different fine cues within
        # one family are still distinguished in guidance and diagnostics.
        scenes = {_CUES[key][0] for key in self.current} - {"neutral"}
        return "mixed" if len(scenes) > 1 else next(iter(scenes), "neutral")

    @property
    def detail_needed(self) -> bool:
        return bool(
            self.intent == "preference"
            or self.cause_cue
            or self.relation in ("shift", "coexist", "contrast", "continuation", "eased")
            or self.intensity != "unspecified"
            or set(self.current) - _BASIC
        )

    def as_dict(self) -> dict:
        return {
            "current": list(self.current),
            "earlier": list(self.earlier),
            "relation": self.relation,
            "intensity": self.intensity,
            "intent": self.intent,
            "completion_contrast": self.completion_contrast,
            "cause_cue": self.cause_cue,
        }

    def paired_expression(self) -> tuple[str, tuple[str, ...]] | None:
        if self.relation != "coexist" or self.intent != "normal" or self.completion_contrast:
            return None
        return _PAIRS.get(frozenset(self.current))

    def guide(self, *, lean: bool = False) -> str:
        if self.intent == "preference":
            return "这是沟通偏好，不是当前感受；简短确认调整。"
        if self.relation == "continuation":
            return "顺着眼下处境简短接话，不擅断情绪、不急着安排计划。"
        if self.relation == "eased":
            return "感受减弱，以现在为准，不擅自推断开心。"
        if not self.current:
            return ""
        if self.cause_cue == "unknown" or (self.cause_cue and self.relation == "single"):
            return _CAUSE_HINTS[self.cause_cue]
        if lean and self.relation == "single" and set(self.current) <= _BASIC:
            # Standard scene strategy already communicates this basic emotion.
            if self.intensity == "tentative":
                return "措辞留余地。"
            if self.intensity == "strong":
                return "语气稳一些。" if self.scene != "joy" else "可以轻快，不夸大。"
            return ""
        if self.completion_contrast and "joy" not in self.current:
            return "回应完成目标与随后空落的反差，不先恭喜，不解释原因；一两句自然接话。"
        if self.completion_contrast:
            base = "回应完成后的不同感受，不替对方解释原因。"
        elif self.relation == "shift":
            base = "语气跟着转折放松或收敛，以眼下感受为主，不翻旧账。"
        elif pair := self.paired_expression():
            base = pair[0]
        elif self.relation == "coexist":
            base = "回应并存的不同感受，不替人选一边或猜原因。"
        else:
            base = ""
        if self.cause_cue:
            base += _CAUSE_HINTS[self.cause_cue]
        # At most two short goals, no prompt copied from the user's text.
        base += "".join(_CUES[key][2] for key in self.current[:2])
        if self.intensity == "strong":
            base += "可以轻快热情，不夸大。" if self.scene == "joy" else "语气稳一些，不夸大情绪。"
        elif self.intensity == "tentative":
            base += "措辞留余地，不替人下定义。"
        return base


def _labels(text: str) -> tuple[str, ...]:
    found = []
    for clause in _SPLIT.split(text):
        if re.search(r"^\s*(?:如果|要是|假如|\bif\b)", clause, re.I):
            continue
        hits = []
        for label, pattern in PATTERNS.items():
            for match in pattern.finditer(clause):
                before = clause[: match.start()]
                if re.search(r"(?:原以为|本以为|以为)(?:自己|我)?(?:今天|这次)?会(?:有点|特别|非常|很|挺)?$", before):
                    continue
                if _NEGATED.search(before):
                    continue
                third = _THIRD.search(before)
                # "我为同事开心" and "我同事很开心" have different subjects.
                if (
                    third
                    and not _SELF.search(before[third.start() :])
                    and not re.search(
                        r"(?:^|我|也|真心)(?:真的|真心|确实|也|很|挺)*[为替](?:他|她|对方|朋友|同事).{0,6}$", before
                    )
                ):
                    continue
                hits.append((match.start(), label))
        for _, label in sorted(hits):
            if label not in found:
                found.append(label)
    return tuple(found[:3])


_CALM_CORRECTION = re.compile(r"(?:不是|并不|没有|不觉得|不再|不)(?:很|特别)?(?:焦虑|紧张|担心|不安)")
_CALM_TASK = re.compile(r"给我|帮我|告诉我|如何|怎么|为什么|请问|[？?]")


def calm_correction(text: str, reading: AffectiveReading | None) -> bool:
    """An explicit current-state correction without a practical request, not generic calm."""
    own = _QUOTE.sub("", text)
    return bool(
        reading
        and reading.current == ("calm",)
        and (_CALM_CORRECTION.search(own) or (reading.relation == "shift" and bool(reading.earlier)))
        and not _CALM_TASK.search(own)
    )


def could_continue(text: str) -> bool:
    return bool(_FOLLOWUP.search(_QUOTE.sub("", text)))


def read_affect(text: str, previous: str = "", *, prior: AffectiveReading | None = None) -> AffectiveReading:
    # Entire input is examined locally; no user substrings escape the function.
    # A conditional factual question is not a self-reported emotional episode.
    if len(text) > 4096:
        return AffectiveReading(intent="non_affective")
    text = _QUOTE.sub("", text)
    if _PREF.search(text):
        later = re.search(r"但现在|不过现在|而现在|现在我|现在其实|但此刻|此刻我", text)
        if later and _labels(text[later.end() :]):
            # A clearly stated present state after a teaching instruction is
            # this turn's affective context, not the conditional preference.
            text = text[later.end() :]
        else:
            return AffectiveReading(intent="preference")
    if _EXCLUDED.search(text) or re.search(r"^\s*(?:如果|要是|\bif\b)", text, re.I):
        return AffectiveReading(intent="non_affective")
    parts = _TRANSITION.split(text)
    if len(parts) == 1 and re.search(r"之前|以前|起初|刚开始|原本|本来|一开始|刚才", text):
        parts = re.split(r"现在|如今|此刻|目前", text, maxsplit=1)
    current = _labels(parts[-1]) if len(parts) > 1 else _labels(text)
    earlier = _labels("，".join(parts[:-1])) if len(parts) > 1 else ()
    if len(parts) == 1 and len(current) < 2 and (previous or prior) and _FOLLOWUP.search(text):
        # Explicit mixed feelings in the current turn take priority over a
        # vague continuation marker; a real time transition is handled above.
        previous_reading = prior or read_affect(previous)
        old = previous_reading.current or (
            previous_reading.earlier if previous_reading.relation == "continuation" else ()
        )
        if old and set(old) != set(current):
            earlier = old
    completion = bool(_COMPLETION.search(text) and "emptiness" in current)
    relation = (
        "shift"
        if earlier and current and set(earlier) != set(current)
        else ("coexist" if len(current) > 1 else "single" if current else "none")
    )
    if completion and relation == "single":
        relation = "contrast"
    if not current and earlier:
        if len(parts) > 1 and re.search(r"不再|不.{0,8}了|减轻|缓和", parts[-1]):
            relation = "eased"
        elif not re.search(r"怎么|帮我|请给|给我|怎么办|\bhow\b", text, re.I):
            relation = "continuation"
    intent = "normal"
    if not current and any(pattern.search(text) for pattern in PATTERNS.values()):
        intent = "non_affective"
    current_text = parts[-1]
    intensity = (
        "tentative" if _SOFT.search(current_text) else "strong" if _INTENSE.search(current_text) else "unspecified"
    )
    return AffectiveReading(
        current,
        earlier,
        relation,
        intensity if current else "unspecified",
        intent=intent,
        completion_contrast=completion,
        cause_cue=_cause_cue(current_text, current) if not completion else "",
    )


def preference_nuance(text: str) -> str:
    """One explicitly taught fine-emotion preference; do not treat it as current affect."""
    text = _QUOTE.sub("", text)
    if not _PREF.search(text):
        return ""
    labels = _labels(text)
    return labels[0] if len(labels) == 1 and labels[0] not in _BASIC else ""


# Local finite opener IDs; do not retain original phrases or embeddings. A
# repeated category is a diagnostic hint, not proof of an unnatural answer.
_OPENERS = {
    "validation": r"^(?:我(?:很|能|完全|可以)?(?:理解|懂|体会)|我明白|能理解|可以理解|I (?:understand|get it))",
    "reflection": r"^(?:听起来|看起来|感觉(?:上|你)|it sounds like|sounds like)",
    "comfort": r"^(?:别担心|别难过|没关系|不要太|慢慢来|don't worry)",
    "celebration": r"^(?:太棒了|太好了|恭喜你|真不错|congratulations)",
    "service": r"^(?:您好|当然可以|很高兴为您|好的[，,：:]|hello|certainly)",
}
OPENER_IDS = frozenset(_OPENERS)


def opener_id(text: str) -> str:
    return next((key for key, pattern in _OPENERS.items() if re.search(pattern, text.strip(), re.I)), "")


def opener_repeated(opener: str, recent: list[str]) -> bool:
    return bool(opener and recent[-5:].count(opener) >= 2)


def cadence_guidance(recent: list[str]) -> str:
    """Choose one short fixed hint from the last two replies. No retention or prompt interpolation."""
    replies = [text.strip() for text in recent[-2:]]
    if len(replies) < 2 or not all(replies):
        return ""
    for pattern, hint in (
        (r"[？?]$", "这次用陈述句收尾，给对方留白。"),
        (r"[！!]", "收一点语气，用具体细节表达在意。"),
        (r"不必|不用|不需要|别急|慢慢来", "换掉劝慰句式，直接回应事情本身。"),
        (r"一边.{1,24}一边|既.{1,24}又|一方面.{1,24}另一方面", "别再对仗列感受，从一个具体瞬间切入。"),
    ):
        if all(re.search(pattern, text) for text in replies):
            return hint
    return ""


def opener_guidance(recent: list[str]) -> str:
    repeated = next((key for key in reversed(recent[-5:]) if opener_repeated(key, recent)), "")
    return {
        "validation": "直接说事情细节，不用先声明理解。",
        "reflection": "换个自然切入点，不例行说听起来。",
        "comfort": "别用安慰口号起头，接住具体处境。",
        "celebration": "点出具体好事，换个庆祝开头。",
        "service": "省去客服式开场，直接切入。",
    }.get(repeated, "")


_CONTRAST_ACK = re.compile(
    r"空落|空虚|空下来|心里.{0,6}空|不适应|没着落|不知道(?:该)?(?:做什么|干什么)|"
    r"(?:突然|一下子?).{0,7}(?:停下|闲下|松下来|没事做)|(?:结束|考完).{0,8}(?:不习惯|有点空)|"
    r"无所适从|静下来|没方向|没目标|不知道下一步|绷着.{0,12}松|那股劲.{0,8}(?:松|卸)"
)


def contrast_acknowledged(reply: str, reading: AffectiveReading | None) -> bool:
    """Narrow local evidence of addressing the explicit completion/emptiness contrast."""
    return bool(reading and reading.completion_contrast and _CONTRAST_ACK.search(reply))


def premature_celebration(reply: str, query: str, reading: AffectiveReading | None) -> bool:
    """Conservative soft warning, not a judge of the user's emotional state."""
    if (
        reading is None
        or not reading.completion_contrast
        or "joy" in reading.current
        or re.search(r"请(?:你)?恭喜我|给我一句恭喜|一起庆祝|为我庆祝", query)
    ):
        return False
    return bool(
        re.search(r"恭喜|太棒|太好了|好消息|努力.{0,12}回报|值得庆祝", reply) and not _CONTRAST_ACK.search(reply)
    )


def trim_contrast_opening(reply: str, query: str, reading: AffectiveReading | None) -> tuple[str, bool]:
    """Remove only a generic premature celebration, preserving the actual answer.

    Do not substitute canned prose or rewrite substantive factual information.
    Respect explicit celebration requests, mixed joy, and noncontrast turns.
    """
    if (
        reading is None
        or not reading.completion_contrast
        or "joy" in reading.current
        or re.search(r"请(?:你)?恭喜我|给我一句恭喜|一起庆祝|为我庆祝", query)
    ):
        return reply, False
    trimmed = re.sub(r"^\s*(?:恭喜你|太棒了|太好了)[，。！!,.:：]+\s*", "", reply, count=1)
    if trimmed != reply and len(trimmed.strip()) >= 8 and _CONTRAST_ACK.search(trimmed):
        return trimmed, True
    return reply, False


def celebration_direction(rows):
    recent = [row for row in list(rows)[-24:] if row["scene"] == "joy" and row["model_calls"]]
    if not any(row["opener"] == "celebration" for row in recent[-3:]):
        return ""
    return (
        "直接回应这件好事的具体细节，省掉庆祝感叹词。",
        "从对方这次的感受说起，不用惯用的祝贺开头。",
        "用一句具体的话分享喜悦，别先感叹或总结。",
    )[len(recent) % 3]


def trim_celebration(text):
    match = re.fullmatch(r"(?:太好了|太棒了|真不错)[！!，,。]\s*([^，。！？!?,\s].{5,})", text)
    if (
        not match
        or not re.search(r"[一-鿿]{4}", match[1])
        or re.match(r"但|不过|可是|然而|否则|却|因为|所以", match[1])
    ):
        return text
    return match[1]
