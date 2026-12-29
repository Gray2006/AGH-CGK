"""Bounded personal continuity and outcome evaluation, without raw transcripts."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from .expression import expression_scene
from .initiative import unreliable_memory
from .nuance import OPENER_IDS, preference_nuance, read_affect
from .semantic import MOTIFS

DAY_MS = 24 * 60 * 60 * 1000
TTL_MS = 30 * DAY_MS
MILESTONE_TTL_MS = 180 * DAY_MS
SCENES = {
    "anxiety": "担心或紧张",
    "hurt": "失落或委屈",
    "anger": "生气",
    "fatigue": "疲惫",
    "joy": "开心或期待",
    "relief": "释然",
    "mixed": "多种感受并存",
}
# Memory can retain a clearly reported calm state without treating it as joy
# or introducing another emotion strategy/feedback key.
MEMORY_SCENES = {**SCENES, "calm": "平静"}
# Topic categories are deliberately coarse and fixed, never names, identifiers,
# health conditions, addresses, or free-form user-supplied strings.
_TOPICS = {
    "interview": (r"面试|复试|求职|\bjob interview\b", "面试"),
    "performance": (r"演讲|上台|汇演|\b(?:speech|presentation)\b", "演讲"),
    "study": (r"考试|学习|课程|作业|\b(?:exam|study)\b", "学习"),
    "work": (r"工作|同事|加班|报告|项目|\b(?:work|colleague)\b", "工作"),
    "creative": (r"画画|写作|创作|绘画|\b(?:drawing|writing)\b", "创作"),
    "partner": (r"伴侣|\bpartner\b", "伴侣"),
    "friendship": (r"朋友|\bfriend\b", "朋友"),
    "family": (r"家人|\bfamily\b", "家人"),
}
TOPICS = frozenset(_TOPICS) | {"relationship"}  # legacy profiles
STYLES = frozenset(("gentle", "natural", "listening", "concise", "playful", "plain"))
STYLE_KEYS = frozenset(f"{scene}.{style}" for scene in SCENES for style in STYLES)
_STYLE_PATTERNS = {
    "listening": r"先听|只想倾诉|少给建议|不要给建议|别急着给建议|不说教",
    "concise": r"简短|少说|一两句|短一点",
    "gentle": r"温柔|委婉|柔和|不要太直白|别太直白",
    "playful": r"幽默|轻松一点|俏皮",
    "plain": r"直接说|直截了当|不用安慰",
    "natural": r"自然一点|正常说|恢复默认",
}
_STYLE_HINTS = {
    "listening": "若本轮只想倾诉，留出表达空间，不主动布置任务。",
    "concise": "尽量一两句，保留具体内容。",
    "gentle": "语气柔和、有分寸，不用命令式句型。",
    "playful": "只在轻松或好消息中自然一点，不拿痛苦开玩笑。",
    "plain": "先讲重点，仍保持礼貌尊重。",
    "natural": "",
}
# Local zero-token answers must be standalone affirmative recall queries.
# A compound turn can still use the stored fact as model context, without
# discarding the rest of the user's request.
_RECALL = re.compile(
    r"(?:(?:请问)?(?:你)?(?:还)?记得[^，。！？；,!?;\n]{1,40}(?:感受|心情|情绪|状态)"
    r"(?:吗|是什么|怎么样|如何|呢)?|"
    r"(?:我)?(?:上次|之前|以前|那次)[^，。！？；,!?;\n]{1,30}"
    r"(?:什么感受|什么心情|怎么样的心情|什么情绪|什么状态)(?:吗|呢)?)"
    r"[？?。]?"
)
_REFERENCE_DENIAL = re.compile(
    r"(?:别|不要|不用|不想|请勿)(?:再|继续|帮我)*(?:提|谈|聊|问|记|回忆|保存)|忘掉|忘记|清除|删除"
    r"|假设|假如|如果|举例|例如|翻译|引用|转述|[“”「」‘’『』\x60\"]"
)
_NEW_EPISODE = re.compile(r"另一次|另一个|新的(?:一场|一次|面试|项目|考试)|下一场|第二次|新一轮")
_RECALL_BOUNDARY = re.compile(r"(?<=[。！？?；;])|[\n]|[，,](?=然后|顺便|另外|再|并且|帮我|给我)")
_PRIVATE = re.compile(r"姓名|账号|密码|住址|邮箱|电话|手机号码|身份证|https?://|@|\d{5}", re.I)


def personal_topic(text: str) -> str | None:
    text = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’', "", text)
    if _PRIVATE.search(text):
        return None
    hits = [key for key, (pattern, _) in _TOPICS.items() if re.search(pattern, text, re.I)]
    # Interview is more specific than work/study, not a second concurrent topic.
    if "interview" in hits:
        hits = [key for key in hits if key not in ("work", "study")]
    if "performance" in hits and "study" in hits:
        hits.remove("study")
    return hits[0] if len(hits) == 1 else None


_VARIANTS = {
    "worry": ("anxiety", "担心", "有些担心"),
    "wronged": ("hurt", "委屈", "觉得委屈"),
    "anticipation": ("joy", "期待", "很期待"),
}


def _valid_variant(value, key, scene):
    if key not in value:
        return True
    code = value[key]
    return isinstance(code, str) and code in _VARIANTS and _VARIANTS[code][0] == value[scene]


# Only closed categories from the bounded social grammar, never participant names.
_EPISODES = {
    "argument": ("friendship", "和朋友吵架", "和朋友吵过架"),
    "reconciled": ("friendship", "和朋友和好", "和朋友和好了"),
    "reunion": ("family", "和家人团聚", "和家人团聚了"),
    "credit": ("work", "同事抢了我的功劳", "同事抢了你的功劳"),
    "support": ("work", "同事支持了我", "同事支持了你"),
}


def _episode_allowed(topic, value, key):
    code = value.get(key)
    return key not in value or (isinstance(code, str) and code in _EPISODES and _EPISODES[code][0] == topic)


def valid_topics(data: dict[str, Any]) -> bool:
    if not isinstance(data, dict) or len(data) > len(TOPICS):
        return False
    return all(
        topic in TOPICS
        and isinstance(value, dict)
        and _episode_allowed(topic, value, "episode")
        and (
            "previous_episode" not in value
            or (value.get("previous") is not None and _episode_allowed(topic, value, "previous_episode"))
        )
        and set(value) - {"variant", "previous_variant", "episode", "previous_episode"}
        == {"scene", "previous", "count", "last_ms"}
        and _valid_variant(value, "variant", "scene")
        and _valid_variant(value, "previous_variant", "previous")
        and isinstance(value["scene"], str)
        and value["scene"] in MEMORY_SCENES
        and (value["previous"] is None or (isinstance(value["previous"], str) and value["previous"] in MEMORY_SCENES))
        and type(value["count"]) is int
        and 1 <= value["count"] <= 32
        and type(value["last_ms"]) is int
        and 0 <= value["last_ms"] <= 10**14
        for topic, value in data.items()
    )


def current_topics(data: dict[str, dict[str, Any]], now: int, *, ttl_ms: int = TTL_MS) -> dict[str, dict[str, Any]]:
    return {key: value.copy() for key, value in data.items() if 0 <= now - value["last_ms"] <= ttl_ms}


def consolidate_topic(
    milestones: dict[str, dict[str, Any]],
    previous: dict[str, dict[str, Any]],
    observed: dict[str, dict[str, Any]],
    text: str,
    now: int,
) -> dict[str, dict[str, Any]]:
    """One bounded coarse milestone per topic, only explicit or separated evidence.

    A read, repeated reference within a day, hypothetical, or third-party report
    cannot refresh the longer retention interval. No content text is retained.
    """
    retained = current_topics(milestones, now, ttl_ms=MILESTONE_TTL_MS)
    topic = personal_topic(text)
    if not topic or topic not in observed or observed[topic] == previous.get(topic):
        return retained
    value = observed[topic]
    old = current_topics(previous, now).get(topic)
    text = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’', "", text)
    important = bool(
        re.search(r"这件事对我很重要|这对我很重要|请(?:长期|一直)记住|我想长期记住|请记住这件事", text)
        and not re.search(r"不要记|别记|不用记|不想记|假设|如果|假如", text)
    )
    separated = bool(old and now - old["last_ms"] >= DAY_MS)
    if important or separated:
        retained[topic] = value.copy()
    return retained


def _personal_report(text):
    """Allow a bounded shared experience with a separate first-person feeling."""
    social = re.fullmatch(
        r"(?:我(?:和|跟|与)(?:朋友|同事|同学|家人)(?:吵架|争吵|闹矛盾|和好|团聚|见面|聚会|合作|一起工作)(?:了)?|"
        r"(?:同事|同学|朋友|家人)(?:抢了我的功劳|表扬了我|批评了我|误会了我|帮助了我|支持了我))[，,]\s*"
        r"(我(?:现在|当时|真的|觉得|感到|有点|特别|很|非常|挺|太)*"
        r"(?:难过|伤心|失落|开心|高兴|生气|愤怒|紧张|焦虑|委屈|松了口气))[。！!]?",
        text.strip(),
    )
    return social[1] if social else text


def observe_topic(data: dict[str, dict[str, Any]], text: str, now: int) -> dict[str, dict[str, Any]]:
    """Only explicit first-person self-report tied to one allowed category."""
    active = current_topics(data, now)
    topic = personal_topic(text)
    report = _personal_report(text)
    if (
        topic is None
        or unreliable_memory(report)
        or mentions_topic_recall(text)
        or not re.search(r"我|自己|\bI\b|\bmy\b", text, re.I)
        or re.search(
            r"以后|下次|希望你|假设|假如|如果|例如|比如|你应该|我把|我说的|替[他她]问|帮[他她]问|"
            r"不要记|别记|不用记|不想记|不要保存|别保存|不想保存",
            text,
        )
    ):
        return active
    # Prefer the current explicit report rather than a historical/retracted
    # cue. Legacy cues are only a fallback when no finer reading is present.
    reading = read_affect(report)
    if reading.current:
        scene = "calm" if reading.current == ("calm",) else reading.scene
    elif reading.earlier or reading.intent != "normal":
        return active
    else:
        scene = expression_scene(report)
    if scene not in MEMORY_SCENES:
        return active
    old = active.get(topic)
    active[topic] = {
        "scene": scene,
        "previous": (old["scene"] if old["scene"] != scene else old["previous"]) if old else None,
        "count": min(32, old["count"] + 1) if old else 1,
        "last_ms": now,
    }
    if old:
        previous = old.get("episode" if old["scene"] != scene else "previous_episode")
        if previous:
            active[topic]["previous_episode"] = previous
        prior = old.get("variant" if old["scene"] != scene else "previous_variant")
        if prior:
            active[topic]["previous_variant"] = prior
    if report != text:
        for code, (domain, phrase, _) in _EPISODES.items():
            if domain == topic and phrase in text:
                active[topic]["episode"] = code
    for code, (kind, word, _) in _VARIANTS.items():
        if scene == kind and word in report and not re.search(r"不|没|之前|以前|上次|当时|过去|后来|曾经", report):
            active[topic]["variant"] = code
    return active


def topic_reference(
    data: dict[str, dict[str, Any]],
    query: str,
    now: int,
    *,
    milestones: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    if not data and not milestones:
        return None
    recalling = mentions_topic_recall(query)
    if _REFERENCE_DENIAL.search(query) or (
        not recalling and (unreliable_memory(_personal_report(query)) or _NEW_EPISODE.search(query))
    ):
        return None
    key = personal_topic(query)
    if not recalling and re.search(r"(?:朋友|家人|同事|同学)(?:说|觉得|感到|告诉我|很|特别)", query):
        return None
    value = current_topics(data, now).get(key or "")
    older = False
    if not value and milestones and recalling:
        value = current_topics(milestones, now, ttl_ms=MILESTONE_TTL_MS).get(key or "")
        older = value is not None
    if not value:
        return None
    return {
        "topic": key,
        "category": _TOPICS[key][1],
        "prior_scene": MEMORY_SCENES[value["scene"]],
        "recency": (
            "较早"
            if older
            else "过去一天内"
            if now - value["last_ms"] < DAY_MS
            else "过去一周内"
            if now - value["last_ms"] < 7 * DAY_MS
            else "一周或更早"
        ),
        "prior_transition": MEMORY_SCENES.get(value["previous"]),
        **({"memory_tier": "milestone"} if older else {}),
        **({k: value[k] for k in ("episode", "previous_episode") if k in value} if recalling else {}),
        **({k: value[k] for k in ("variant", "previous_variant") if k in value} if recalling else {}),
    }


def recall_feeling(record, concise=False, followup=False, variant=0):
    """Use past tense instead of an appended disclaimer."""
    if not record:
        return "那次你是什么心情，我没有记清楚。"
    words = {
        "担心或紧张": "有些紧张",
        "失落或委屈": "有些失落",
        "开心或期待": "心里挺开心的",
        "生气": "有些生气",
        "疲惫": "有点累",
        "释然": "有种释然的感觉",
        "平静": "心里很平静",
        "多种感受并存": "心情有点复杂",
    }
    topic = record["category"]
    old = record.get("memory_tier") == "milestone"
    when = "更早那次" if old else "那次"
    earlier = record["prior_transition"]
    latest = record["prior_scene"]
    feeling = _VARIANTS[record["variant"]][2] if "variant" in record else words.get(latest, latest)
    if "episode" in record and not followup:
        event = _EPISODES[record["episode"]][2]
        if earlier:
            first = (
                _VARIANTS[record["previous_variant"]][2]
                if "previous_variant" in record
                else words.get(earlier, earlier)
            )
            if record.get("previous_episode") == "argument" and record["episode"] == "reconciled":
                if variant == 1:
                    return f"你说和朋友吵架时{first}。后来你们和好了，你说那时{feeling}。"
                if variant == 2:
                    return f"和朋友吵架时，你{first}。后来和好了，你说自己{feeling}。"
                return f"你和朋友吵架那会儿{first}，后来你说你们和好了，{feeling}。"
            return f"你先前说自己{first}，后来提到{event}时，说自己{feeling}。"
        return f"{when}你说{event}，当时{feeling}。"
    if earlier:
        first = (
            _VARIANTS[record["previous_variant"]][2] if "previous_variant" in record else words.get(earlier, earlier)
        )
        if latest == "平静":
            feeling = "已经平静下来了"
        if followup:
            return f"那时说起{topic}，一开始你{first}。后来你说，自己{feeling}。"
        if concise:
            return f"{when}说起{topic}，你起初{first}，后来{feeling}。"
        lead = f"{when}聊到{topic}时，你说自己" if old else f"记得。刚聊到{topic}时，你说自己"
        return f"{lead}{first}，后来又说{feeling}。"
    if followup:
        return f"嗯，你当时说自己{feeling}。"
    if concise or old:
        return f"{when}聊到{topic}时，你说自己{feeling}。"
    return f"你说起{topic}的那会儿，提过自己{feeling}。"


def transition_hint(reference, text, scene):
    """Use only coarse, recent self-reports; shared categories need not denote the same event."""
    if not reference or not scene or not re.search(r"我|自己", text) or unreliable_memory(_personal_report(text)):
        return ""
    if re.search("别记|不用记|不要保存|忘掉|不想记|不要记|下次|以后|另一次|另一个|新的", text):
        return ""
    prior = reference["prior_scene"]
    if scene == "mixed" and prior in (SCENES["joy"], SCENES["relief"]):
        return "给当下并存的感受都留点空间，别催对方选一种心情，也别替对方解释原因。"
    if scene == "fatigue" and prior in (SCENES["anxiety"], SCENES["anger"]):
        return "先接住此刻的累，别把之前的情绪当成疲惫的原因，也不急着追问。"
    if scene == "joy" and prior == SCENES["anxiety"]:
        return "顺着眼下的开心，不擅自宣布结果或认定之前的担心已经消失。"
    if scene == "relief" and prior in (SCENES["anxiety"], SCENES["fatigue"]):
        return "这次能松口气，顺着当下的轻松回应，不推断结果或认定是同一件事。"
    if scene == "joy" and prior in (SCENES["hurt"], SCENES["anger"]):
        return "顺着这次说的开心回应，不重提之前的不快，不推断矛盾已经化解。"
    if scene == "hurt" and prior == SCENES["joy"]:
        return "当前的失落优先，别沿用先前庆祝的口吻，不把两次经历强行串联。"
    if scene == "anxiety" and prior == SCENES["relief"]:
        return "回应眼下的新顾虑，不用上次的释然否定现在的担心。"
    return ""


def asks_topic_recall(text: str) -> bool:
    """Only a standalone, unambiguous recall request may bypass generation."""
    return (
        not _REFERENCE_DENIAL.search(text)
        and not re.search(r"然后|顺便|另外|并且|以及|帮我|给我|告诉我|写下|写出", text)
        and bool(_RECALL.fullmatch(text.strip()))
        and personal_topic(text) is not None
    )


def mentions_topic_recall(text: str) -> bool:
    """Recall within a compound turn is evidence context, not a local answer."""
    if not re.search(r"记得|上次|之前|以前|那次", text) or _REFERENCE_DENIAL.search(text):
        return False
    return (
        any(asks_topic_recall(part.strip().rstrip("；;")) for part in _RECALL_BOUNDARY.split(text))
        and personal_topic(text) is not None
    )


def _conditional_style_choice(text: str) -> str | None:
    if re.search(r"这次|本次|这回|仅此", text) or not re.search(r"以后|下次|每当|我希望|我喜欢", text):
        return None
    if not re.search(r"(?:时|的时候|每当|以后我)", text):
        return None
    # Prefer the last clear instruction in a correction, not the first cue.
    final = re.split(r"但(?:是)?|不过|改成|而是|现在希望", text)[-1]
    matches = []
    for style, pattern in _STYLE_PATTERNS.items():
        for match in re.finditer(pattern, final, re.I):
            before = final[max(0, match.start() - 8) : match.start()]
            if re.search(r"(?:不想|不要|别|不用|不必|不喜欢)(?:太|那么|总是|过于)?$", before):
                continue
            matches.append((match.start(), style))
    if matches:
        return max(matches)[1]
    if re.search(r"(?:不要|别|不想|不用)(?:太|那么|过于)?(?:温柔|委婉|幽默|俏皮|简短|直接)", final):
        return "natural"
    return None


def contextual_style(text: str) -> tuple[str, str] | None:
    """Explicit, persistent conditional preference, never model-derived instructions."""
    text = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’', "", text)
    scene = expression_scene(text)
    choice = _conditional_style_choice(text)
    return (scene, choice) if scene in SCENES and choice else None


def contextual_nuance_style(text: str) -> tuple[str, str] | None:
    """Only store a narrowly and explicitly taught fine-emotion preference."""
    text = re.sub(r'“[^”]*”|「[^」]*」|"[^"]*"|‘[^’]*’', "", text)
    label = preference_nuance(text)
    choice = _conditional_style_choice(text)
    return (label, choice) if label and choice else None


def style_hint(style: str, move: str, scene: str) -> str:
    if style == "playful" and scene not in ("joy", "relief"):
        return "语气自然，不开可能让对方不舒服的玩笑。"
    if style == "listening" and move.startswith("help."):
        return "本轮对方明确需要办法，给具体帮助，语气温和。"
    return _STYLE_HINTS.get(style, "")


_FLAGS = frozenset(
    ("expression", "semantic", "fallback", "parrot", "context", "boundary", "empty", "role", "unfulfilled")
)


@dataclass
class OutcomeWindow:
    """A bounded ledger: measured warning, fallback and feedback stay separate."""

    rows: dict[str, dict[str, Any]] = field(default_factory=dict)

    def record(
        self,
        rid: str,
        scene: str,
        flags: set[str],
        *,
        repaired: bool,
        strategy: str = "",
        replaced: str = "",
        style: str = "natural",
        draft_problem: bool = False,
        model_calls: int = 0,
        input_tokens: int = 0,
        output_tokens: int = 0,
        retry_kind: str = "none",
        motif: str = "",
        opener: str = "",
        opening_repeat: bool = False,
        revision_input_tokens: int | None = None,
        revision_output_tokens: int | None = None,
    ) -> None:
        from .expression import EXPRESSION_KEYS

        if not rid or rid in self.rows:
            return
        self.rows[rid] = {
            "scene": scene if scene in SCENES else "neutral",
            "flags": sorted(flags & _FLAGS),
            "repaired": repaired,
            "strategy": strategy if strategy in EXPRESSION_KEYS else "",
            "replaced": replaced,
            "style": "plain" if style == "direct" else style if style in STYLES else "natural",
            "draft_problem": bool(draft_problem),
            "model_calls": model_calls,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "retry_kind": retry_kind,
            "motif": motif if motif in MOTIFS else "",
            "opener": opener if opener in OPENER_IDS else "",
            "opening_repeat": bool(opening_repeat and opener in OPENER_IDS),
            "revision_input_tokens": revision_input_tokens,
            "revision_output_tokens": revision_output_tokens,
        }
        if len(self.rows) > 64:
            del self.rows[next(iter(self.rows))]

    def _rated_rows(self, rated: dict[str, str]):
        """Compare recent clean votes within a scene, in delivery order even for late feedback."""
        for rid, row in self.rows.items():
            key, signal = row["strategy"], rated.get(rid)
            if not key or row["flags"] or not row["model_calls"] or row["scene"] != key.partition(".")[0]:
                continue
            if signal in ("liked", "accepted", "disliked", "corrected"):
                yield row, 1 if signal in ("liked", "accepted") else -1

    def _votes(self, rated: dict[str, str]) -> dict[str, list[int]]:
        histories = {}
        for row, vote in self._rated_rows(rated):
            histories.setdefault(row["strategy"], []).append(vote)
        return histories

    def strategy_trends(self, rated: dict[str, str]) -> dict[str, dict[str, int | str]]:
        """Compare disjoint groups of four attributable ratings, without inferring causality."""
        trends = {}
        for key, votes in self._votes(rated).items():
            if len(votes) < 8:
                continue
            prior, recent = votes[-8:-4].count(1), votes[-4:].count(1)
            delta = recent - prior
            trends[key] = {
                "prior_positive": prior,
                "recent_positive": recent,
                "trend": "declining" if delta <= -2 else "improving" if delta >= 2 else "stable",
            }
        return trends

    def substitution_vetoes(self, rated):
        attempts = {}
        for rid, row in self.rows.items():
            if row["replaced"] and row["strategy"]:
                pair = f"{row['replaced']}->{row['strategy']}"
                attempts.setdefault(pair, []).append((row, rated.get(rid)))
        vetoes = {}
        for pair, history in attempts.items():
            recent = history[-4:]
            if any(row["flags"] for row, _ in recent):
                vetoes[pair] = "quality_warning"
            elif len(recent) >= 2 and all(signal in ("disliked", "corrected") for _, signal in recent[-2:]):
                vetoes[pair] = "negative_streak"
        for pair, report in self._replacement_results(rated).items():
            if report.get("replication", {}).get("verdict") == "gain_lost":
                vetoes.setdefault(pair, "gain_lost")
        return vetoes

    def strategy_rollbacks(self, rated: dict[str, str]) -> dict[str, str]:
        histories = self._votes(rated)
        # A single reversal cannot trigger a rollback. New votes or eviction can lift it.
        stable = {k: v[-4:].count(1) for k, v in histories.items() if len(v) >= 4}
        decisions = {}
        blocked = self.substitution_vetoes(rated)
        for key, positives in stable.items():
            if positives > 1:
                continue
            peers = [k for k, count in stable.items() if count >= 3 and k.partition(".")[0] == key.partition(".")[0]]
            peers = [p for p in peers if f"{key}->{p}" not in blocked]
            if peers:
                decisions[key] = max(peers, key=stable.get)
        return decisions

    def strategy_trials(self, rated: dict[str, str]) -> dict[str, str]:
        """Try one under-observed listening alternative after a sustained reversal."""
        from .expression import EXPRESSION_KEYS

        histories = self._votes(rated)
        rollbacks = self.strategy_rollbacks(rated)
        trials = {}
        for key, history in histories.items():
            if key in rollbacks or len(history) < 8 or history[-8:-4].count(1) < 3 or history[-4:].count(1) > 1:
                continue
            # Count even unscored substitutions against the trial cap, and stop on an explicit rejection.
            attempts = [row for row in self.rows.values() if row["replaced"] == key]
            if len(attempts) >= 4 or any(row["flags"] for row in attempts):
                continue
            scene = key.partition(".")[0]
            choices = sorted(
                candidate
                for candidate in EXPRESSION_KEYS
                if candidate.partition(".")[0] == scene
                and candidate != key
                and candidate.partition(".")[2] not in ("next", "boundary", "choice")
                and len(histories.get(candidate, ())) < 4
                and -1 not in histories.get(candidate, ())
            )
            if attempts:
                choices = [candidate for candidate in choices if candidate == attempts[-1]["strategy"]]
            if choices:
                trials[key] = max(choices, key=lambda candidate: len(histories.get(candidate, ())))
        return trials

    def _replacement_results(self, rated):
        """Score only actual substitutions. Never reuse the winner's pre-switch votes as evidence."""
        histories = {}
        reviews = {}
        for row, vote in self._rated_rows(rated):
            key, old = row["strategy"], row["replaced"]
            histories.setdefault(key, []).append(vote)
            if not old or len(histories.get(old, ())) < 4:
                continue
            baseline = histories[old][-4:].count(1)
            if baseline > 1:
                continue
            pair = f"{old}->{key}"
            if pair not in reviews or reviews[pair]["anchor"] != len(histories[old]):
                reviews[pair] = {"anchor": len(histories[old]), "baseline_positive": baseline, "votes": []}
            reviews[pair]["votes"].append(vote)
        for review in reviews.values():
            review.pop("anchor")
            history = review.pop("votes")
            votes = history[-4:]
            if len(history) >= 8:
                a, b = history[-8:-4].count(1), votes.count(1)
                review["replication"] = {
                    "earlier_positive": a,
                    "later_positive": b,
                    "verdict": "repeated_gain" if min(a, b) >= 3 else "gain_lost" if a >= 3 else "unconfirmed",
                }
            positives = votes.count(1)
            review.update(
                samples=len(votes),
                positive=positives,
                verdict=(
                    "insufficient"
                    if len(votes) < 4
                    else "improved"
                    if positives >= 3
                    else "inconclusive"
                    if positives > review["baseline_positive"]
                    else "no_gain"
                ),
            )
        return reviews

    def replacement_review(self, rated):
        reviews = self._replacement_results(rated)
        for pair, reason in self.substitution_vetoes(rated).items():
            if pair in reviews and reviews[pair]["verdict"] == "improved":
                reviews[pair].update(verdict="needs_review", reason=reason)
                if "replication" in reviews[pair]:
                    reviews[pair]["replication"]["verdict"] = "needs_review"
        return reviews

    def rolling_scores(self, rated: dict[str, str], base: dict[str, int]) -> dict[str, int]:
        """Recompute a reversible preference from actual, attributable outcomes only."""
        votes = self._votes(rated)
        scores = base.copy()
        for key, history in votes.items():
            if len(history) < 3:
                continue
            recent = history[-6:]
            # Two consistent reversals can cancel a saturated older preference.
            total = sum(recent) + sum(recent[-2:])
            if recent[-2:] == [-1, -1]:
                total = min(-1, total)
            elif recent[-2:] == [1, 1]:
                total = max(1, total)
            scores[key] = max(-4, min(4, total))
        return scores

    def summary(self, rated: dict[str, str]) -> dict[str, Any]:
        def aggregate(rows):
            optional = [r for r in rows if r["retry_kind"] == "optional"]
            split_known = all(r.get("revision_input_tokens") is not None for r in optional)
            optional_tokens = (
                sum(r["revision_input_tokens"] + r["revision_output_tokens"] for r in optional) if split_known else None
            )
            total_tokens = sum(r["input_tokens"] + r["output_tokens"] for r in rows)
            return {
                "turns": len(rows),
                "warning_turns": sum(bool(set(row["flags"]) - {"fallback"}) for row in rows),
                "fallback_turns": sum("fallback" in row["flags"] for row in rows),
                "problem_turns": sum(bool(row["flags"]) for row in rows),
                "problem_rate": round(sum(bool(row["flags"]) for row in rows) / len(rows), 4) if rows else None,
                "semantic_repeat_turns": sum("semantic" in row["flags"] for row in rows),
                "repeated_opening_turns": sum(row.get("opening_repeat", False) for row in rows),
                "repaired_turns": sum(row["repaired"] for row in rows),
                "draft_problem_turns": sum(row["draft_problem"] for row in rows),
                "model_calls": sum(row["model_calls"] for row in rows),
                "extra_model_calls": sum(max(0, row["model_calls"] - 1) for row in rows),
                "input_tokens": sum(row["input_tokens"] for row in rows),
                "output_tokens": sum(row["output_tokens"] for row in rows),
                "optional_retry_attempts": len(optional),
                "optional_revision_tokens": optional_tokens,
                "optional_revision_token_share": round(optional_tokens / total_tokens, 4)
                if optional_tokens is not None and total_tokens
                else None,
            }

        rows = list(self.rows.values())
        split = len(rows) // 2
        feedback = [rated[rid] for rid in self.rows if rid in rated]
        early = aggregate(rows[:split]) if len(rows) >= 8 else None
        recent = aggregate(rows[split:]) if len(rows) >= 8 else None
        trend = "insufficient_samples"
        if early and recent:
            delta = recent["problem_rate"] - early["problem_rate"]
            trend = (
                "review_needed" if delta >= 0.2 else "fewer_detected_problems" if delta <= -0.2 else "no_clear_change"
            )
        grouped: dict[str, list[dict[str, Any]]] = {}
        for row in rows:
            if row["strategy"]:
                grouped.setdefault(row["strategy"], []).append(row)
        return {
            **aggregate(rows),
            "positive_feedback": sum(v in ("liked", "accepted") for v in feedback),
            "negative_feedback": sum(v in ("corrected", "disliked") for v in feedback),
            "early": early,
            "recent": recent,
            "trend": trend,
            "by_strategy": {key: aggregate(value) for key, value in grouped.items()},
            "note": "Heuristic outcomes and user feedback are separate; no causal or human-quality claim.",
        }

    @classmethod
    def restore(cls, rows: dict[str, Any]) -> OutcomeWindow:
        from .expression import EXPRESSION_KEYS

        if not isinstance(rows, dict) or len(rows) > 64:
            raise ValueError("invalid outcome window")
        clean = {}
        for rid, row in rows.items():
            if not isinstance(rid, str) or not rid or len(rid) > 200 or not isinstance(row, dict):
                raise ValueError("invalid outcome window")
            row = {
                "strategy": "",
                "replaced": "",
                "style": "natural",
                "draft_problem": False,
                "model_calls": 0,
                "input_tokens": 0,
                "output_tokens": 0,
                "retry_kind": "none",
                "motif": "",
                "opener": "",
                "opening_repeat": False,
                "revision_input_tokens": None,
                "revision_output_tokens": None,
                **row,
            }
            if (
                set(row)
                != {
                    "scene",
                    "flags",
                    "repaired",
                    "strategy",
                    "replaced",
                    "style",
                    "draft_problem",
                    "model_calls",
                    "input_tokens",
                    "output_tokens",
                    "retry_kind",
                    "motif",
                    "opener",
                    "opening_repeat",
                    "revision_input_tokens",
                    "revision_output_tokens",
                }
                or type(row["model_calls"]) is not int
                or not 0 <= row["model_calls"] <= 2
                or any(type(row[k]) is not int or row[k] < 0 for k in ("input_tokens", "output_tokens"))
                or row["retry_kind"] not in ("none", "optional", "critical")
                or row["motif"] not in (*MOTIFS, "")
                or row["opener"] not in (*OPENER_IDS, "")
                or type(row["opening_repeat"]) is not bool
                or (row["opening_repeat"] and not row["opener"])
                or (row["revision_input_tokens"] is None) != (row["revision_output_tokens"] is None)
                or any(
                    row["revision_" + key] is not None
                    and (
                        type(row["revision_" + key]) is not int
                        or not 0 <= row["revision_" + key] <= row[key]
                        or (row["model_calls"] < 2 and row["revision_" + key] != 0)
                    )
                    for key in ("input_tokens", "output_tokens")
                )
                or row["scene"] not in (*SCENES, "neutral")
                or type(row["repaired"]) is not bool
                or type(row["draft_problem"]) is not bool
                or row["strategy"] not in (*EXPRESSION_KEYS, "")
                or row["replaced"] not in (*EXPRESSION_KEYS, "")
                or (
                    row["replaced"]
                    and (
                        not row["strategy"]
                        or row["strategy"] == row["replaced"]
                        or any(key.partition(".")[0] != row["scene"] for key in (row["strategy"], row["replaced"]))
                    )
                )
                or row["style"] not in STYLES
                or not isinstance(row["flags"], list)
                or not all(isinstance(flag, str) and flag in _FLAGS for flag in row["flags"])
            ):
                raise ValueError("invalid outcome window")
            clean[rid] = row
        return cls(clean)
