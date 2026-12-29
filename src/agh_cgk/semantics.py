"""Source-scoped semantic events. Parsing is local and never writes to memory."""

import re
import unicodedata
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Statement:
    subject: str
    relation: str
    value: str
    source: str
    at: int
    status: str = "current"
    evidence: str = "reported"
    condition: str = ""
    cause: str = ""
    until: int | None = None

    def __post_init__(self):
        for field in (self.subject, self.relation, self.value, self.source):
            if type(field) is not str or not field or field.strip() != field or len(field) > 256:
                raise ValueError("invalid statement field")
        if any(type(x) is not str or x.strip() != x or len(x) > 256 for x in (self.condition, self.cause)):
            raise ValueError("invalid qualifier")
        if self.status not in ("current", "historical", "planned", "tentative", "denied"):
            raise ValueError("invalid statement status")
        if self.evidence not in ("reported", "inferred", "verified"):
            raise ValueError("invalid evidence")
        if self.evidence == "inferred" and self.status == "current":
            raise ValueError("an inference needs confirmation")
        if type(self.at) is not int or not 0 <= self.at < 2**63:
            raise ValueError("invalid timestamp")
        if self.until is not None and (type(self.until) is not int or not self.at < self.until < 2**63):
            raise ValueError("invalid expiry")


def revise_preference(text):
    """A changed activity does not imply a new preference."""
    return re.fullmatch(
        r"我(?:以前|曾经)?喜欢(?P<old>[一-鿿A-Za-z ]{2,40})[,，]"
        r"(?:不过|但)?(?:后来|现在|如今|最近)?(?:我)?(?:已经)?改"
        r"(?P<new>(?:打|坐|骑|用|喝|吃|学|玩|穿|乘)[一-鿿A-Za-z ]{1,30}?)了[。！!]?",
        text,
    )


def extract(text, source, at):
    """Conservative Chinese candidates. Integrations can also supply typed statements directly."""
    from .user_relation import everyday

    text = unicodedata.normalize("NFKC", text.strip())
    if (
        len(text) > 240
        or everyday.unreliable_memory(text)
        or everyday.DENY.search(text)
        or everyday._SENSITIVE.search(text)
    ):
        return ()
    if re.search(r"才怪|反话|开玩笑|保密|别存|私密|密钥|口令|不确定|没准|也许|假如|可能|[「」“”]", text):
        return ()

    if re.search(r"[\x00-\x1f]|(?:做|把|因为|学|研究) +(?:,|弄明白|学会|[。!]|$)", text):
        return ()

    def event(relation, value, status="current", subject="我", **kw):
        return Statement(subject.strip(), relation, value.strip(), source, at, status, **kw)

    if re.search("不是|并非|不再喜欢|我不喜欢|我不在|并未|没有去", text) and not everyday.withdrawal(text):
        return ()
    if m := re.fullmatch(r"我(?:现在)?在([一-鿿]{2,10})工作[。!]?", text):
        return (event("工作地", m[1]),)
    if m := re.fullmatch(r"我在([一-鿿]{2,12})时喜欢([一-鿿]{2,20})[。!]?", text):
        return (event("喜欢", m[2], condition=m[1]),)
    if m := re.fullmatch(r"因为([^,]{2,30}),我(?:现在)?改用([一-鿿A-Za-z]{2,20})了?[。!]?", text):
        return (event("使用", m[2].removesuffix("了"), cause=m[1]),)
    if (m := revise_preference(text)) and all(v == v.strip() for v in m.groups()):
        return (event("喜欢", m["old"], "historical"), event("活动", m["new"]))
    body = text.rstrip("。！!")
    if m := re.fullmatch(r"我喜欢([一-鿿A-Za-z]{2,40})[,，](?:但|不过)?[那这](?:都|已经)?是.{1,8}前的事了", body):
        return (event("喜欢", m[1], "historical"),)
    # Keep motion separate from employment. A change of city cannot
    # establish a new employer or a present location.
    clauses = body.split(",")
    if work := re.fullmatch(r"我(?:之前|以前|曾经|过去)(?:一直)?在([一-鿿]{2,10})工作", clauses[0]):
        events = [event("工作地", work[1], "historical")]
        for clause in clauses[1:]:
            if past := re.fullmatch(r"(?:去年|前年|后来|上个月|之后)(?:我)?去了([一-鿿]{2,10})", clause):
                events.extend(
                    [event("到访", past[1], "historical"), event("工作地", past[1], "tentative", evidence="inferred")]
                )
            elif future := re.fullmatch(r"(?:现在|将来|接下来)?(?:我)?(?:准备|计划|打算)去([一-鿿]{2,10})", clause):
                events.append(event("目的地", future[1], "planned"))
            elif current := re.fullmatch(r"(?:现在|如今)(?:我)?在([一-鿿]{2,10})工作", clause):
                events.append(event("工作地", current[1]))
            else:
                return ()
        return tuple(events)
    if m := re.fullmatch(
        r"我(?:正在|在)做([\w -]{2,30}),([一-鿿]{2,10})是"
        r"([零一二三四五六七八九十百点两\d.]+(?:伏特?|安培?|瓦特?|V|A|W))",
        body,
    ):
        return (event("项目", m[1]), event(m[2], m[3], subject=m[1]))
    if m := re.fullmatch(r"(?:我)?(?:接下来|以后|现在)?(?:准备|计划|打算)(?:研究|学习|学) *([\w+.-]{2,40})", body):
        return (event("学习", m[1], "planned"),)
    if m := re.fullmatch(r"(?:我)?(?:今天)?(?:终于)?把([\w +.-]{2,40})(?:弄明白|学会)了", body):
        return (event("理解", m[1]),)
    if m := re.fullmatch(r"我(?:最近|现在)?(?:正在|在)学 *([A-Za-z]{2,8}\d{1,4})", body):
        return (event("学习", m[1]),)
    if (old := everyday.withdrawal(text)) and old.startswith("我喜欢"):
        return (event("喜欢", old[3:], "denied"),)
    if (note := everyday.observation(text)) and (
        m := re.fullmatch(r"我(?:最近|现在|一直)?(喜欢|在学|在做|在研究|习惯|偏爱)(.+)", note)
    ):
        return (event(m[1], m[2]),)
    return ()


def assessment(events, as_of, *, require_verified=False):
    """Resolve a single-valued slot. Never revive an expired or denied revision."""
    if type(require_verified) is not bool:
        raise ValueError("require_verified must be boolean")
    if type(as_of) is not int or not 0 <= as_of < 2**63:
        raise ValueError("invalid timestamp")
    events = tuple(e for e in events if e.at <= as_of)
    if len({(e.subject, e.relation, e.condition) for e in events}) > 1:
        raise ValueError("select a single subject, relation and condition")
    latest = {}
    for e in sorted(events, key=lambda x: x.at):
        if e.status == "current":
            latest[e.source] = e
        elif e.status == "denied":
            if e.source not in latest or latest[e.source].value == e.value:
                latest[e.source] = e
        elif e.status == "historical" and e.source in latest and latest[e.source].value == e.value:
            del latest[e.source]
    active = [e for e in latest.values() if e.until is None or as_of < e.until]
    positives = {e.value for e in active if e.status == "current"}
    negatives = {e.value for e in active if e.status == "denied"}
    if len(positives) > 1 or positives & negatives:
        state = "conflict"
    elif positives and require_verified and not any(e.status == "current" and e.evidence == "verified" for e in active):
        state = "unverified"
    elif positives:
        state = "current"
    elif any(e.status == "tentative" and (e.until is None or as_of < e.until) for e in events):
        state = "unconfirmed"
    elif any(e.until is not None and e.until <= as_of for e in latest.values()):
        state = "expired"
    else:
        state = "unknown"
    questions = {
        "unverified": "Which independent measurement could disprove this claim?",
        "conflict": "Which primary record resolves the conflicting values?",
        "unconfirmed": "What direct observation would confirm this inference?",
        "expired": "Which current source can replace the expired evidence?",
        "unknown": "Which authorized source defines the missing fact?",
    }
    return {
        "state": state,
        "value": next(iter(positives)) if state == "current" else None,
        "sources": tuple(sorted(e.source for e in active)),
        "question": questions.get(state),
    }
