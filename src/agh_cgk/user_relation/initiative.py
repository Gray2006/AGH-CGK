"""Local, bounded event memory and initiative scoring for opt-in proactive conversation.

No raw chat, names, inferred diagnoses, or arbitrary fetched instructions are persisted.
A score represents a functional action preference, not consciousness or user sentiment.
"""

from __future__ import annotations

import re
from uuid import uuid4

HOUR = 3_600_000
DAY = 24 * HOUR
EVENT_CAP = 12

LABELS = {
    "interview": "面试",
    "exam": "考试",
    "study": "学习",
    "project": "项目",
    "creative": "作品",
    "presentation": "演讲",
    "travel": "旅行",
    "exercise": "运动",
    "meeting": "会议",
}
_TERMS = {
    "interview": r"面试|复试|\binterview\b",
    "exam": r"考试|考研|测验|\bexam\b",
    "study": r"学习|复习|写论文|\bstudying\b",
    "project": r"项目|报告|\bproject\b",
    "creative": r"作品|画画|写作|绘画|\bpainting\b",
    "presentation": r"演讲|答辩|\bpresentation\b",
    "travel": r"旅行|旅游|\btrip\b",
    "exercise": r"运动|跑步|比赛|\bexercise\b",
    "meeting": r"会议|开会|\bmeeting\b",
}
_PHASES = frozenset(("upcoming", "recent", "open", "milestone", "public_update"))
_SENSITIVE = re.compile(
    r"病|诊断|治疗|药物|医院|手术|心理疾病|抑郁|焦虑症|恐慌发作|心理咨询|创伤|丧亲|去世|死亡|怀孕|流产|自杀|自残|想死|家暴|性侵|离婚|债务|借款|账户|密码|验证码|"
    r"手机号|身份证|住址|银行卡|\d{6,}|https?://|\b(?:suicide|self.harm|medical|illness|debt|password|address)\b",
    re.I,
)
_THIRD = re.compile(r"朋友|同事|同学|家人|他要|她要|他们|替人|帮别人|\b(?:my friend|my colleague|someone else)\b", re.I)
_SELF = re.compile(r"我|\b(?:I|my|me)\b", re.I)
_NEGATION = re.compile(r"不是我|我没有|我不去|我不参加|我还没决定|我没安排|\b(?:not me|i am not going)\b", re.I)
_STOP_ALL = re.compile(
    r"(?:以后|今后|从现在起)?(?:别|不要|停止|禁止|不用)(?:再|自动|主动|自己)*(?:给我发消息|发消息给我|发消息|找我聊天|打扰我|主动联系我|联系我|跟我聊天|主动聊天)|"
    r"\b(?:stop (?:messaging|contacting) me|do not message me|don't message me)\b",
    re.I,
)
_MUTE = re.compile(
    r"请勿追问|别再追问|别提|别再提|不要再提|不要追问|别问|不要问|不想再聊|不用再问|不想聊|不想提|别再问|不要再问|"
    r"\b(?:don't ask|do not ask|stop asking)\b",
    re.I,
)
_RESOLVED = re.compile(
    r"已经解决|取消了|不用跟进|不需要跟进|不再准备|已经结束|不去了|不参加了|\b(?:cancelled|canceled|resolved)\b", re.I
)
_UPCOMING = re.compile(
    r"明天|后天|今晚|今天要|今天有|下周|即将|要参加|要去|准备去|\b(?:tomorrow|tonight|next week)\b", re.I
)
_RECENT = re.compile(r"昨天|今天|刚刚|刚.{0,8}(?:结束|完|回来)|最近|刚收到|\b(?:today|yesterday|just finished)\b", re.I)
_OPEN = re.compile(r"还在|正在|最近在|准备|还没完成|想做|计划|\b(?:working on|preparing|planning)\b", re.I)
_MILESTONE = re.compile(
    r"(?:终于|成功|顺利).{0,14}(?:完成|通过|做到了|拿下|发表|获奖|提交)|(?:通过了|完成了|获奖了|被选中)|\b(?:passed|completed|won)\b",
    re.I,
)
_NEW = re.compile(r"又要|再次|新一轮|下一场|新的|第二次|\banother\b", re.I)


_QUIET_SIGNAL = re.compile(
    r"想死|自杀|自残|不想活|撑不住了|恐慌发作|严重崩溃|\b(?:suicide|self.harm|want to die)\b", re.I
)


def needs_outreach_quiet(text: str) -> bool:
    # Conservative pacing only, not a medical assessment: no indication is stored.
    return bool(_QUIET_SIGNAL.search(text))


def valid_category(key: object) -> bool:
    return isinstance(key, str) and (key in LABELS or bool(re.fullmatch(r"host_[a-z][a-z0-9_]{1,31}", key)))


def valid_host_label(label: object) -> bool:
    return (
        isinstance(label, str)
        and bool(re.fullmatch(r"[一-鿿A-Za-z][\w \-·]{1,39}", label))
        and not _SENSITIVE.search(label)
    )


_HYPOTHETICAL = re.compile(
    r"如果|假如|假设|(?<!主)要是|万一|倘若|假使|比如|例如|举例|翻译|转述|听说|据说|"
    r"要不要|会不会|有没有|是否|怎样|怎么办|吗$|么$|呢$|尚未确定|没(?:有)?确定|没定|"
    r"\b(?:if|suppose|what if|imagine|whether|would|could|should i)\b",
    re.I,
)
_UNCERTAIN = re.compile(
    r"(?:没(?:有)?|未)(?:最终|正式|完全)(?:确定|确认|决定)|可能|也说不准|说不准|没准|或许|说不好|不确定|没空|没想好|没决定|未确定|没确认|未确认|待定|看情况|据说|也许|大概|不一定|说不定|好像|似乎|估计|希望|打算|考虑|暂定|未必|不清楚|还没决定|"
    r"\b(?:might|maybe|perhaps|probably|possibly|unsure|not sure|may|could be)\b",
    re.I,
)
_DENIED = re.compile(
    r"(?:没(?:有)?|不(?:再|会|想|用|能|打算)?|未)(?:去|参加|安排|准备|计划|打算|要|有|做|进行|是|开|能|通过|完成|确定)|"
    r"没有|没了|不准备|不出席|不打算|不想参加|不会|不去|不参加|无需|不需要|未安排|不(?:再)?(?:面试|考试|开会|旅行|运动|学习)|没(?:面试|考试|会议|项目)|"
    r"延期|推迟|改期|不确定|待定|不方便|"
    r"\b(?:not|no|never|won't|don't|isn't|can't|cannot|didn't|haven't)\b",
    re.I,
)
_WITHDRAW = re.compile(r"不(?:再|会)?(?:去|参加|出席)了?|取消(?:了)?|\b(?:cancelled|canceled)\b", re.I)
_NO_CHANGE = re.compile(
    r"(?:并不|没有|没|未|不要|别|不想|不会|不打算|不是|不能|不该|不)"
    r"(?:被|要|再)?(?:取消|结束|解决|不去|不参加|别问)|\bnot cancel",
    re.I,
)
_QUOTES = re.compile(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’|`[^`]*`|『[^』]*』')
_JOIN = re.compile(r"\s*(?:和|与|还有|及|以及|、|或|and|or)\s*", re.I)
_OPTOUT = re.compile(
    r"(?:不要|别|不用|禁止|请勿|不想)(?:再|给我|帮我)*(?:记住|记下|记|记录|保存|存储)|"
    r"\bdo not (?:save|remember|record)\b",
    re.I,
)


def _clauses(text: str):
    """Quoting and conditional scope must survive commas. A new sentence resets scope."""
    for sentence in re.findall(r"[^。！？!?;；.\n]+[。！？!?;；.\n]?", text):
        conditional = bool(
            re.search(r"^(?:比如|例如|假设|翻译|转述|听说|据说|(?:朋友|同事|他|她)说)", sentence.strip())
        )
        for part in re.split(r"[,，]|但是|不过|然后|(?<!不)但|\bbut\b", sentence, flags=re.I):
            clause = part.strip().rstrip("。！!;；.")
            if not clause:
                continue
            if re.search(r"如果|假如|假设|万一|倘若|(?<!主)要是|\b(?:if|suppose|imagine)\b", clause, re.I):
                conditional = True
            if conditional or re.search(r"什么意思|是不是|为何|为什么|引用", clause):
                continue
            # A polite suffix does not invalidate an explicit stop request.
            statement = clause
            if _STOP_ALL.search(clause) or _MUTE.search(clause):
                statement = re.sub(r"(?:好吗|可以吗|行吗|好么)?[？?]?$", "", clause)
            if re.search(r"[？?]", statement) or _HYPOTHETICAL.search(statement):
                continue
            if _THIRD.search(clause) or re.search(
                r"(?:他|她|别人|同事|朋友)(?:说|问|的)|帮[他她]|替[他她]|\b(?:he|she|they|his|her)\b", clause, re.I
            ):
                continue
            yield clause


def _targets(clause, patterns):
    hits = sorted(
        (m.start(), -len(m[0]), key, m.end()) for key, p in patterns.items() for m in re.finditer(p, clause, re.I)
    )
    groups = []
    for start, _, key, end in hits:
        if groups and start < groups[-1][1]:
            continue
        if groups and _JOIN.fullmatch(clause[groups[-1][1] : start]):
            groups[-1][1] = end
            groups[-1][2].add(key)
        else:
            groups.append([start, end, {key}])
    return groups


_ASSUMED_EVENT = re.compile(r"(?:原|本|还|误)?以为|误认为|想当然|\b(?:thought|assumed)\b", re.I)
_RETRACT_EVENT = re.compile(
    r"(?:通知|消息|结果|说法|信息).{0,8}(?:(?:说|记|弄|搞|发|报)错了|有误|错误|撤回|不准确)"
    r"|(?:我)?(?:刚才|之前|上次|方才)(?:说|记)错了"
    r"|\b(?:the result was incorrect|the message was wrong|i was mistaken)\b",
    re.I,
)
_NEGATED_RETRACTION = re.compile(r"(?:没(?:有)?|不是|并非|未|不曾)(?:说|记|弄|搞|发|报)错|(?:没有|并非)有误")


def retracted_event_categories(text: str, patterns=None) -> set[str]:
    """A clear retraction invalidates a prior single-category event, not another topic.

    Without an independently clear replacement, abstain rather than assume
    the opposite outcome. Inferred corrections never mute a future event.
    """
    if (
        not _SELF.search(text)
        or not _RETRACT_EVENT.search(text)
        or _NEGATED_RETRACTION.search(text)
        or re.search(r"(?:发错|说错)(?:了)?(?:人|群|地址|收件人|话|词|名字)", text)
        or _HYPOTHETICAL.search(text)
        or _THIRD.search(text)
        or _QUOTES.search(text)
        or re.search(r"[？?]", text)
    ):
        return set()
    categories = {key for key, pattern in (patterns or _TERMS).items() if re.search(pattern, text, re.I)}
    return categories if len(categories) == 1 else set()


def controls(text: str, custom_labels: dict[str, str] | None = None) -> tuple[bool, set[str], set[str]]:
    """Bind each command to its nearest argument, never to every topic in the message."""
    patterns = {**_TERMS, **{k: re.escape(v) for k, v in (custom_labels or {}).items()}}
    mute, resolved = set(), set()
    stop = False
    for clause in _clauses(_QUOTES.sub("。", text)):
        if _MUTE.search(clause) or _STOP_ALL.search(clause):
            clause = re.sub(r"^(?:我)?希望(?:你)?(?=(?:以后|今后|从现在起)?(?:别|不要|不用|停止|禁止))", "", clause)
        if re.search(r'["「」“”‘’`『』]', clause) or _UNCERTAIN.search(clause):
            continue
        if re.search(r"不是(?:说|让你|叫你)?(?:别|不要)|没(?:有)?(?:说|让你|叫你)(?:别|不要)", clause):
            continue
        stop |= bool(_STOP_ALL.search(clause))
        groups = _targets(clause, patterns)
        for pattern, dest in ((_MUTE, mute), (_RESOLVED, resolved), (_WITHDRAW, resolved)):
            for trigger in pattern.finditer(clause):
                if dest is resolved and _NO_CHANGE.search(clause):
                    continue
                left = [g for g in groups if g[1] <= trigger.start()]
                right = [g for g in groups if g[0] >= trigger.end()]
                # Prefix commands take a following noun. Completed predicates bind backwards.
                backward = trigger[0].endswith("了") or pattern is _RESOLVED or clause[trigger.end() :].startswith("了")
                if left and (backward or not right):
                    dest.update(left[-1][2])
                elif right:
                    dest.update(right[0][2])
    return stop, mute, resolved | retracted_event_categories(text, patterns)


def unreliable_memory(text: str) -> bool:
    """Do not let speculation, quotations or opt-outs become durable personal facts."""
    return any(p.search(text) for p in (_HYPOTHETICAL, _UNCERTAIN, _OPTOUT, _THIRD, _QUOTES)) or bool(
        re.search(r"[？?]|不参加|没参加|没有参加|不去|没有安排|不会参加|未参加", text)
    )


def infer_event(text: str, now: int, offset: int) -> dict | None:
    """Infer at most one unambiguous user event; never infer permission."""
    if (
        len(text) > 400
        or _SENSITIVE.search(text)
        or _OPTOUT.search(text)
        or _ASSUMED_EVENT.search(text)
        or retracted_event_categories(text)
        or re.search(r'["「」“”‘’`『』]', text)
    ):
        return None
    # Keep the qualifier attached to the preceding event, before clause splitting.
    text = re.sub(
        r"(?:[,，]\s*(?:但(?:是)?|不过)?|但(?:是)?|不过)\s*(?:也|还|其实|目前|现在|尚)*"
        r"(?:(?:可能|也许|或许|说不定)(?:会)?(?:取消|延期|改期|不去|不参加)(?=\s*(?:[，,。；;！？!?]|了|$))|"
        r"(?:没(?:有)?|未|不)(?:最终|完全|正式)?(?:确定|决定|确认|定)|不一定|待定)",
        "待定，",
        text,
    )
    candidates = []
    contradicted = set()
    for clause in _clauses(text):
        if re.search(
            r"别再|不要再|不用再|没打算|帮我模拟|模拟面试|能不能|是不是|can I |do I |will I ",
            clause,
            re.I,
        ):
            continue
        if not _SELF.search(clause):
            continue
        matched = [key for key, pattern in _TERMS.items() if re.search(pattern, clause, re.I)]
        if any(p.search(clause) for p in (_NEGATION, _DENIED, _UNCERTAIN, _STOP_ALL, _MUTE, _RESOLVED, _WITHDRAW)):
            contradicted.update(matched)
            continue
        # A historical outcome is not automatically a fresh reason to initiate
        # chat; the normal explicit recall path may still retain its category.
        if re.search(
            r"上次|以前|之前|那次|去年|很久以前|\b(?:last time|previously|years? ago)\b", clause, re.I
        ) and not (_NEW.search(clause) or _UPCOMING.search(clause)):
            continue
        if len(matched) > 1:
            return None
        if matched and any(p.search(clause) for p in (_MILESTONE, _UPCOMING, _RECENT, _OPEN)):
            candidates.append((matched[0], clause))
    if len(candidates) != 1:
        return None
    key, text = candidates[0]
    if key in contradicted:
        return None
    local_day = (now + offset * 60_000) // DAY * DAY - offset * 60_000
    if _MILESTONE.search(text):
        phase, due = "milestone", now + HOUR
    elif _UPCOMING.search(text):
        phase = "upcoming"
        days = (
            2
            if "后天" in text
            else 1
            if re.search(r"明天|tomorrow", text, re.I)
            else 7
            if re.search(r"下周|next week", text, re.I)
            else 0
        )
        due = min(now + 7 * DAY, max(now + HOUR, local_day + days * DAY + 18 * HOUR))
    elif _RECENT.search(text):
        phase, due = "recent", now + HOUR
    elif _OPEN.search(text):
        phase, due = "open", now + 6 * HOUR
    else:
        return None
    return {"category": key, "phase": phase, "due": due, "observed": now, "new": bool(_NEW.search(text))}


def add_event(
    state: dict,
    category: str,
    phase: str,
    now: int,
    due: int,
    *,
    topic: str | None = None,
    source_digest: str | None = None,
    new: bool = False,
) -> str | None:
    """Coalesce repeat mentions and preserve attempted state; never store the input text."""
    if category in state["muted_events"] or not 0 <= due - now <= 7 * DAY:
        return None
    if phase not in _PHASES or (not valid_category(category) and category != "public_update"):
        raise ValueError("unsupported event category or phase")
    if (category == "public_update") != (phase == "public_update") or (category == "public_update") != bool(topic):
        raise ValueError("public update requires an authorized topic")
    prune_events(state, now)
    for event in state["recent_events"]:
        same = event["category"] == category and event["topic"] == topic
        # A new event with a verified distinct source, explicit new occurrence, or changed date may replace.
        changed_date = phase == "upcoming" and event["phase"] == "upcoming" and abs(event["due"] - due) >= DAY
        distinct_source = bool(source_digest and event["source_digest"] != source_digest)
        new_occurrence = new and now - event["observed"] >= DAY
        if same and not (new_occurrence or changed_date or distinct_source):
            if not event["attempted"] and phase != event["phase"] and phase in ("recent", "milestone", "open"):
                event.update(phase=phase, observed=now, due=due, expires=due + 2 * DAY)
            return event["id"]
    event_id = uuid4().hex
    state["recent_events"] = [e for e in state["recent_events"] if e["category"] != category or e["topic"] != topic]
    state["recent_events"].append(
        {
            "id": event_id,
            "category": category,
            "phase": phase,
            "topic": topic,
            "observed": now,
            "due": due,
            "expires": due + 2 * DAY,
            "source_digest": source_digest,
            "attempted": False,
        }
    )
    del state["recent_events"][:-EVENT_CAP]
    return event_id


def prune_events(state: dict, now: int):
    state["recent_events"] = [
        e for e in state["recent_events"] if e["expires"] > now and e["category"] not in state["muted_events"]
    ]


def event_candidate(state: dict, now: int, topics: set[str]):
    """Fresh due events outrank a generic research or affect invitation."""
    choices = []
    for e in state["recent_events"]:
        if e["attempted"] or not e["due"] <= now < e["expires"] or (e["topic"] and e["topic"] not in topics):
            continue
        freshness = 1 - min(1.0, max(0, now - e["due"]) / (2 * DAY))
        score = 0.87 + 0.10 * freshness
        choices.append((round(score, 4), e))
    return max(choices, default=None, key=lambda a: (a[0], a[1]["observed"]))


def affect_candidate(state: dict, topics: set[str]):
    """Only a fresh positive/curiosity appraisal may motivate; silence never does."""
    affect = state["affect"]["state"]
    turn = affect["turn_index"]
    topic = state["internal_topic"]
    if topic not in topics or turn <= state["affect_episode_used"]:
        return None
    if affect["uncertainty"] >= 0.48 and affect["valence"] >= -0.32:
        return round(min(0.82, 0.55 + 0.25 * affect["uncertainty"]), 4), "curiosity", topic, turn
    if affect["valence"] >= 0.38:
        return round(min(0.82, 0.55 + 0.25 * affect["valence"]), 4), "positive_interest", topic, turn
    return None


def valid_events(state: dict) -> bool:
    events = state.get("recent_events")
    muted = state.get("muted_events")
    if not isinstance(events, list) or len(events) > EVENT_CAP or not isinstance(muted, list):
        return False
    if (
        len(muted) > 64
        or any(not valid_category(k) and k != "public_update" for k in muted)
        or len(set(muted)) != len(muted)
    ):
        return False
    fields = {"id", "category", "phase", "topic", "observed", "due", "expires", "source_digest", "attempted"}
    for e in events:
        if not isinstance(e, dict) or set(e) != fields:
            return False
        if (
            not isinstance(e["id"], str)
            or not re.fullmatch(r"[a-f0-9]{32}", e["id"])
            or (not valid_category(e["category"]) and e["category"] != "public_update")
            or not isinstance(e["phase"], str)
            or e["phase"] not in _PHASES
            or type(e["attempted"]) is not bool
            or any(type(e[k]) is not int for k in ("observed", "due", "expires"))
            or not 0 <= e["due"] - e["observed"] <= 7 * DAY
            or e["expires"] != e["due"] + 2 * DAY
        ):
            return False
        if e["category"] == "public_update":
            if (
                e["phase"] != "public_update"
                or not isinstance(e["topic"], str)
                or not re.fullmatch(r"[a-z][a-z0-9_-]{1,39}", e["topic"])
                or not isinstance(e["source_digest"], str)
                or not re.fullmatch(r"[a-f0-9]{64}", e["source_digest"])
            ):
                return False
        elif e["topic"] is not None or e["phase"] == "public_update" or e["source_digest"] is not None:
            return False
    return len({e["id"] for e in events}) == len(events)
