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
    r"别再提|不要再提|不要追问|别问|不要问|不想再聊|不用再问|不想聊|不想提|别再问|不要再问|"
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


def controls(text: str, custom_labels: dict[str, str] | None = None) -> tuple[bool, set[str], set[str]]:
    """Explicit opt-out and resolution only; quoted speech cannot change controls."""
    clean = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’', "", text)
    if _THIRD.search(clean):
        return bool(_STOP_ALL.search(clean)), set(), set()
    patterns = {**_TERMS, **{k: re.escape(v) for k, v in (custom_labels or {}).items()}}
    mute = {k for k, p in patterns.items() if _MUTE.search(clean) and re.search(p, clean, re.I)}
    resolved = {k for k, p in patterns.items() if _RESOLVED.search(clean) and re.search(p, clean, re.I)}
    stop = bool(_STOP_ALL.search(clean))
    return stop, mute, resolved


def infer_event(text: str, now: int, offset: int) -> dict | None:
    """Recognize a small set of explicit first-person, nonsensitive event statements.

    This is not a general natural-language date parser or a diary extractor. When in doubt, no memory.
    """
    if len(text) > 400 or any(ch in text for ch in ('"', "「", "」", "“", "”", "`")):
        return None
    if not _SELF.search(text) or _THIRD.search(text) or _NEGATION.search(text) or _SENSITIVE.search(text):
        return None
    if _STOP_ALL.search(text) or _MUTE.search(text) or _RESOLVED.search(text):
        return None
    matched = [k for k, p in _TERMS.items() if re.search(p, text, re.I)]
    if len(matched) != 1:
        return None
    key = matched[0]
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
