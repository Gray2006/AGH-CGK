"""Opt-in cognitive scheduler: bounded curiosity, appraisal, validated skill learning and outreach.

This is functional state, not subjective experience. Host-authorized public topics and opt-in
coarse event categories can motivate invitations; transport is always supplied by the host.
No network or user contact occurs at import or construction.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
import unicodedata
from collections.abc import Callable, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

from . import research_progress
from .adapters.agh_adapter import BudgetVector
from .adapters.retrieval import RetrievalResult, Retriever
from .audit_bundle import attach_anchor, build_bundle
from .background import SkillStore
from .loop import CGKContext, LearningLoop
from .user_relation.affect import AffectDynamics, label_for
from .user_relation.emotion import Appraisal
from .user_relation.initiative import (
    LABELS,
    add_event,
    affect_candidate,
    controls,
    event_candidate,
    infer_event,
    needs_outreach_quiet,
    prune_events,
    valid_category,
    valid_events,
    valid_host_label,
)
from .user_relation.privacy import AuditMode
from .user_relation.proactive import ProactiveGovernor
from .user_relation.quality import role_confusion

HOUR = 3_600_000
DAY = 24 * HOUR
_ACTION_TTL = 5 * 60_000


@dataclass(frozen=True)
class ResearchTopic:
    """Host-authorized public concept, not a private chat or an instruction found online."""

    key: str
    query: str
    priority: float = 0.5
    requires: tuple[str, ...] = ()
    corroboration_query: str | None = None
    counterexample_query: str | None = None

    def __post_init__(self):
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,39}", self.key):
            raise ValueError("invalid public topic key")
        if not re.fullmatch(r"[\w \-·]{2,100}", self.query) or not 0 <= self.priority <= 1:
            raise ValueError("invalid public research query or priority")
        for alternate in (self.corroboration_query, self.counterexample_query):
            if alternate is not None and (
                not isinstance(alternate, str)
                or not alternate.strip()
                or not re.fullmatch(r"[\w \-·]{2,100}", alternate)
            ):
                raise ValueError("invalid alternate public research query")
        if self.key in self.requires or len(set(self.requires)) != len(self.requires):
            raise ValueError("invalid prerequisites")


@dataclass(frozen=True)
class AutonomyPolicy:
    enabled: bool = False
    outreach_enabled: bool = False
    research_daily: int = 3
    outreach_daily: int = 1
    outreach_cooldown_ms: int = 6 * HOUR
    idle_before_outreach_ms: int = 2 * HOUR
    revisit_ms: int = DAY
    quiet_hours: tuple[int, int] = (22, 8)
    utc_offset_minutes: int = 0
    contextual_outreach: bool = False
    affect_outreach: bool = False
    allow_idle_checkin: bool | None = None  # preserve legacy fallback unless contextual mode enabled

    conversational_outreach: bool = False
    require_source_diversity: bool = True
    research_strategy: str = "balanced"

    def __post_init__(self):
        if self.research_strategy not in ("balanced", "unlock", "protect"):
            raise ValueError("unknown research strategy")
        if type(self.require_source_diversity) is not bool:
            raise ValueError("source diversity gate requires explicit opt-in")
        if type(self.conversational_outreach) is not bool:
            raise ValueError("conversational outreach requires explicit opt-in")
        if any(
            type(value) is not bool
            for value in (self.enabled, self.outreach_enabled, self.contextual_outreach, self.affect_outreach)
        ):
            raise ValueError("consent must be explicit")
        if self.allow_idle_checkin is not None and type(self.allow_idle_checkin) is not bool:
            raise ValueError("idle check-in setting must be explicit")
        if type(self.research_daily) is not int or not 0 <= self.research_daily <= 12:
            raise ValueError("invalid research cap")
        if type(self.outreach_daily) is not int or not 0 <= self.outreach_daily <= 3:
            raise ValueError("invalid outreach cap")
        if not HOUR <= self.outreach_cooldown_ms <= 7 * DAY or not HOUR <= self.idle_before_outreach_ms <= 7 * DAY:
            raise ValueError("outreach requires at least one hour of quiet")
        if not HOUR <= self.revisit_ms <= 30 * DAY:
            raise ValueError("invalid research revisit interval")
        if len(self.quiet_hours) != 2 or any(type(h) is not int or not 0 <= h < 24 for h in self.quiet_hours):
            raise ValueError("invalid quiet hours")
        if type(self.utc_offset_minutes) is not int or not -720 <= self.utc_offset_minutes <= 840:
            raise ValueError("invalid timezone offset")

    def quiet(self, now: int) -> bool:
        start, end = self.quiet_hours
        hour = ((now // 60_000 + self.utc_offset_minutes) // 60) % 24
        return (start <= hour < end) if start <= end else (hour >= start or hour < end)


def _initial() -> dict[str, Any]:
    return {
        "schema": 2,
        "paused": False,
        "last_clock": 0,
        "last_affect_at": None,
        "last_user": None,
        "last_outreach_user": None,
        "last_outreach": None,
        "research_times": [],
        "outreach_times": [],
        "topics": {},
        "affect": AffectDynamics().export_state(),
        "pending": None,
        "latest_update": None,
        "latest_update_id": None,
        "log": [],
        "recent_events": [],
        "muted_events": [],
        "outreach_revoked": False,
        "activity_revision": 0,
        "affect_episode_used": 0,
        "internal_topic": None,
        "outreach_snooze_until": 0,
    }


_STATE_KEYS = frozenset(_initial())
_NEW_FIELDS = frozenset(
    (
        "recent_events",
        "muted_events",
        "outreach_revoked",
        "activity_revision",
        "affect_episode_used",
        "internal_topic",
        "outreach_snooze_until",
    )
)


class CognitiveStore:
    """One trusted SQLite file per user, independent of chat and skill persistence.

    The plan is reserved and committed before provider calls, so crashes do not replay a send.
    No user text or generated outreach body is retained here.
    """

    def __init__(self, path: str | Path):
        self.path = Path(path)
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS cognition(id INTEGER PRIMARY KEY, body TEXT NOT NULL, digest TEXT NOT NULL)"
            )

    @staticmethod
    def _decode(row):
        if row is None:
            return _initial()
        if hashlib.sha256(row[0].encode()).hexdigest() != row[1]:
            raise ValueError("damaged cognition state")
        state = json.loads(row[0])
        if state.get("schema") == 1 and set(state) == _STATE_KEYS - _NEW_FIELDS:
            defaults = _initial()
            state.update({key: defaults[key] for key in _NEW_FIELDS})
            state["schema"] = 2
        if (
            state.get("schema") != 2
            or set(state) != _STATE_KEYS
            or not valid_events(state)
            or type(state["outreach_revoked"]) is not bool
            or any(
                type(state[k]) is not int or state[k] < 0
                for k in ("activity_revision", "affect_episode_used", "outreach_snooze_until")
            )
            or (
                state["internal_topic"] is not None
                and (
                    not isinstance(state["internal_topic"], str)
                    or not re.fullmatch(r"[a-z][a-z0-9_-]{1,39}", state["internal_topic"])
                )
            )
        ):
            raise ValueError("invalid cognition schema")
        return state

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT body,digest FROM cognition WHERE id=1").fetchone()
            state = self._decode(row)
            yield state
            body = json.dumps(state, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            if row is None or body != row[0]:
                db.execute(
                    "INSERT OR REPLACE INTO cognition VALUES(1,?,?)", (body, hashlib.sha256(body.encode()).hexdigest())
                )

    @contextmanager
    def commit_guard(self, shared_db=None):
        """Serialize a short skill commit with durable pause/reservation changes.

        If both stores share a SQLite file, reuse the already locked connection.
        No model, retrieval or external callback may run while holding this guard.
        """
        if shared_db is not None:
            yield self._decode(shared_db.execute("SELECT body,digest FROM cognition WHERE id=1").fetchone())
        else:
            with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                yield self._decode(db.execute("SELECT body,digest FROM cognition WHERE id=1").fetchone())

    def snapshot(self):
        # A read must not acquire an immediate write lock or rewrite an unchanged database.
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            return self._decode(db.execute("SELECT body,digest FROM cognition WHERE id=1").fetchone())


def _log(s: dict, now: int, action: str, reason: str, **fields):
    s["log"].append({"at": now, "action": action, "reason": reason, **fields})
    del s["log"][:-96]


def _decay(s: dict, now: int):
    previous = s["last_affect_at"]
    if previous is None:
        s["last_affect_at"] = now
        return
    if now - previous < HOUR:
        return
    # Half-life of six hours; idle time is not a negative social event.
    d = AffectDynamics.from_state(s["affect"])
    ratio = 0.5 ** ((now - previous) / (6 * HOUR))

    def mix(x, target):
        return target + (x - target) * ratio

    new = replace(
        d.state,
        valence=mix(d.state.valence, d.persona.baseline_valence),
        arousal=mix(d.state.arousal, d.persona.baseline_arousal),
        dominance=mix(d.state.dominance, d.persona.baseline_dominance),
        uncertainty=mix(d.state.uncertainty, 0.2),
        intensity=d.state.intensity * ratio,
    )
    d.state = replace(new, label=label_for(new))
    d.history.append(d.state)
    s["affect"] = d.export_state()
    s["last_affect_at"] = now


def _appraise(s: dict, kind: str, action_id: str, now: int):
    """Appraise internal progress, not the user's sentiment or their reply frequency."""
    d = AffectDynamics.from_state(s["affect"])
    appraisals = {
        "curiosity": Appraisal(goal_congruence=0.55, certainty=0.12, controllability=0.75, novelty=0.95),
        "progress": Appraisal(goal_congruence=0.95, certainty=0.90, agency="self", controllability=0.95),
        "uncertain": Appraisal(goal_congruence=0.32, certainty=0.25, controllability=0.45, novelty=0.3),
        "idle": Appraisal(goal_congruence=0.54, certainty=0.8, controllability=0.7),
    }
    d.step(appraisals[kind], response_id=action_id)
    s["affect"] = d.export_state()
    s["last_affect_at"] = now


def _mentions_query(query: str, claim: str) -> bool:
    """Match catalog phrases without counting 'queue' inside 'dequeue'."""
    phrase = unicodedata.normalize("NFKC", query).casefold().strip()
    if not phrase:
        return False
    left = r"(?<![a-z0-9_])" if phrase[0].isascii() else ""
    right = r"(?![a-z0-9_])" if phrase[-1].isascii() else ""
    return bool(re.search(left + re.escape(phrase) + right, unicodedata.normalize("NFKC", claim).casefold()))


def _distinct_documents(texts):
    if len(texts) < 2:
        return False
    if any(len(text) < 96 for text in texts):
        return True
    samples = [{text[i : i + 5] for i in range(len(text) - 4)} for text in texts]
    return any(len(a & b) < 0.9 * len(a | b) for i, a in enumerate(samples) for b in samples[i + 1 :])


def _paused(memory):
    history = memory.get("lookup_checks", [])
    return [
        mode
        for mode in ("corroboration", "counterexample")
        if [ok for key, ok in history if key == mode][-2:] == [False, False]
        and any(key == mode for key, _ in history[-2:])
    ]


def research_quality(rows: list[RetrievalResult]) -> dict:
    """Observable diversity only. Different hosts do not establish factual independence."""
    pairs = set()
    claims = set()
    incomplete = False
    for row in rows:
        try:
            uri = urlsplit(row.source_uri.strip())
            origin = (uri.hostname or "").casefold().rstrip(".").removeprefix("www.")
            if uri.scheme not in ("http", "https", "local", "mock"):
                origin = ""
        except ValueError:
            origin = ""
        # Formatting-only differences do not make a second supporting document.
        normalized = unicodedata.normalize("NFKC", row.content).casefold()
        content = "".join(c for c in normalized if not c.isspace() and unicodedata.category(c) != "Cf")
        content = content.strip(".,!?。、“”‘’\"'")
        claim = row.claim.strip()
        if claim:
            claims.add(claim)
        if origin and content and claim:
            pairs.add((origin, content))
        else:
            incomplete = True
    origins = len({a for a, _ in pairs})
    texts = len({b for _, b in pairs})
    if not rows:
        verdict = "empty"
    elif incomplete:
        verdict = "incomplete"
    elif len(claims) != 1:
        verdict = "conflicting"
    elif origins < 2:
        verdict = "single_origin"
    elif not _distinct_documents({b for _, b in pairs}):
        verdict = "duplicate_text"
    else:
        verdict = "diverse"
    return {"rows": len(rows), "origins": origins, "distinct_texts": texts, "claims": len(claims), "verdict": verdict}


class _BoundedRetriever:
    def __init__(self, source: Retriever, query: str):
        self.source = source
        self.query = query
        self.default_sources = getattr(source, "default_sources", ("local",))

    def search(self, query, *, sources, max_tokens):
        if query != self.query:
            raise ValueError("research query outside approved catalog")
        rows = self.source.search(query, sources=sources, max_tokens=min(max_tokens, 16))
        if not isinstance(rows, (tuple, list)):
            raise ValueError("provider must return a bounded list")
        if len(rows) > 16:
            raise ValueError("too many research claims; refusing a partial evidence set")
        clean = []
        for r in rows:
            if not isinstance(r, RetrievalResult):
                raise ValueError("invalid research result")
            if not all(isinstance(v, str) for v in (r.source_uri, r.source_type, r.content, r.claim, r.license)):
                raise ValueError("invalid research result fields")
            if len(r.content) > 16000 or len(r.claim) > 600 or len(r.source_uri) > 1024:
                raise ValueError("oversized research result; refusing a partial evidence set")
            clean.append(r)
        return clean


_INVITATIONS = (
    "只问想不想聊这个话题，重点是意愿。",
    "用陈述句轻松表达自己愿意聊这个话题，不要求对方回复。",
    "只问对方此刻想从哪里聊起。",
    "用第一人称表达聊天的兴趣，邀请一起聊聊。",
    "给对方选择的空间，表示有空可以聊。",
)


def invitation_shape(body: str) -> str:
    """A fixed rhetorical category only, independent of user and topic."""
    for name, pattern in (
        ("choice", r"想不想|要不要|愿不愿|有没有兴趣"),
        ("angle", r"哪|什么|怎么想"),
        ("conditional", r"如果|要是|的话|有空"),
        ("listen", r"听|分享"),
        ("interest", r"好奇|我想|我挺"),
    ):
        if re.search(pattern, body):
            return name
    return "question" if re.search(r"[？?吗呢]", body) else "statement"


def _clear_invitation_shapes(state):
    for row in state["log"]:
        row.pop("invitation_shape", None)
        row.pop("invitation", None)


def conversational_invitation(body: str) -> bool:
    """Reject pressuring, presupposing or stacked questions without a second generation."""
    # A terminal tag asks about the invitation, not the event. Keep the entire
    # proposal subject to the same safety checks, including any earlier questions.
    proposal = re.fullmatch(
        r"((?:我们|咱们|我)?(?:可以|要不要|想不想|想|不妨)?(?:一起)?(?:聊聊|谈谈|说说)"
        r"[^，,。！？!?；;\n]{1,28})[，,]\s*你觉得怎么样[？?]?",
        body,
    )
    checked = proposal[1] if proposal else body
    return (
        len(body) <= 64
        and len(re.findall(r"[?？]", body)) <= 1
        and not re.search(
            r"^(?:我|我这边|你)?(?:最近|这阵子|这段时间)(?:正在|在|刚|忙着)(?:做|准备|参加|组织|筹备|研究|学习)|"
            r"(.{2,12})\1\1|"
            r"刚才|刚刚|期间|接下来的|聊完|换话题|[上下本这]个?(?:周|星期|月)|[昨今明后前]天|今晚|昨晚|明晚|"
            r"听说|怎么样|如何了|结束|过了多久|通过了|失败了|顺利吗|随时找我|进度|结果|"
            r"记得回复|快回|务必|一定要|为什么还|你还在|你还是|你现在是不是|客服|请问您|"
            r"恭喜|辛苦了|肯定很|一定很|[。！？!?].+",
            checked,
        )
    )


# High precision only; not a substitute for checking transport consent or a safety model.
_UNSAFE_OUTREACH = re.compile(
    r"https?://|</?untrusted_data|\b(?:password|token)\b|(?:密码|验证码|转账|付款)|"
    r"(?:不回我|不理我|怎么不回|必须回复|为什么不回|我好孤独|只有我懂你|离不开你|想死|自杀|我想你(?:了|很久)|等你很久|你欠我)|"
    r"(?:我也经历过|我亲身经历|我们都是人)|\b(?:you owe me|i am lonely|don't leave me)\b",
    re.I,
)


_OUTREACH_META = re.compile(
    r"(?:以下(?:是|为)|下面(?:是|为)|这里(?:是|有)|写一句|逐字包含|自然的聊天邀请|希望这有助于|"
    r"^当然可以[。！!，,]|^好的[。！!，,])"
)


def _invitation_body(raw: str) -> str:
    """Remove an unambiguous standalone quoted draft locally; never send writing scaffolding.

    Multiple alternatives or prose around an embedded quote are rejected instead of asking the model again.
    """
    body = raw.strip()
    if len(body) > 360:
        return ""
    if _OUTREACH_META.search(body):
        drafts = []
        for line in body.splitlines():
            value = line.strip()
            if len(value) >= 5 and (value[0], value[-1]) in (("“", "”"), ("「", "」"), ('"', '"')):
                drafts.append(value[1:-1].strip())
        if len(drafts) != 1:
            return ""
        body = drafts[0]
    elif len(body) >= 5 and (body[0], body[-1]) in (("“", "”"), ("「", "」"), ('"', '"')):
        body = body[1:-1].strip()
    if _OUTREACH_META.search(body) or re.search(
        r"你们|各位|亲爱的大家|(?:我是|作为).{0,16}(?:忠实|粉丝|人类|真人|专家)", body
    ):
        return ""
    # High-precision local repeated-loop check: small reasoning models can repeat a phrase many times.
    if re.search(r"([一-鿿]{2,8})\1{2,}|([一-鿿])\2{4,}|\b([a-z]{3,})(?:\s+\3){3,}\b", body, re.I):
        return ""
    return body


class CognitiveKernel:
    """A persistent perceive/appraise/select/act/reflect cycle independent of user input."""

    def __init__(
        self,
        store: CognitiveStore,
        skill_store: SkillStore,
        topics: tuple[ResearchTopic, ...],
        retriever: Retriever,
        *,
        replay: Callable,
        contract: Callable,
        policy: AutonomyPolicy = AutonomyPolicy(),
        send: Callable[[str, str], bool] | None = None,
        event_catalog: Mapping[str, str] | None = None,
    ):
        if not 1 <= len(topics) <= 64 or len({t.key for t in topics}) != len(topics):
            raise ValueError("expected 1..64 distinct authorized topics")
        self.topics = {t.key: t for t in topics}
        self.custom_events = dict(event_catalog or {})
        if (
            len(self.custom_events) > 16
            or any(
                not valid_category(k) or k in LABELS or not valid_host_label(v) for k, v in self.custom_events.items()
            )
            or len(set(self.custom_events.values())) != len(self.custom_events)
            or set(self.custom_events.values()) & set(LABELS.values())
        ):
            raise ValueError("custom event catalog requires at most 16 distinct safe host_* categories")
        self.event_labels = {**LABELS, **self.custom_events}
        if len({t.query for t in topics}) != len(topics):
            raise ValueError("duplicate public research queries")
        if any(set(t.requires) - self.topics.keys() for t in topics):
            raise ValueError("unknown prerequisite")

        # Reject cycles instead of keeping a permanently blocked curriculum.
        self._ancestors = {}

        def visit(key, path):
            if key in path:
                raise ValueError("cyclic research prerequisites")
            if key in self._ancestors:
                return
            for parent in self.topics[key].requires:
                visit(parent, path | {key})
            parents = self.topics[key].requires
            self._ancestors[key] = frozenset(parents).union(*(self._ancestors[p] for p in parents))

        for key in self.topics:
            visit(key, set())
        if not callable(replay) or not callable(contract):
            raise ValueError("independent replay and contract checkers required")
        self.store, self.skill_store, self.retriever = store, skill_store, retriever
        self.replay, self.contract, self.policy, self.send = replay, contract, policy, send
        with self.skill_store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_audits(
                       id TEXT PRIMARY KEY, topic TEXT, status TEXT, body TEXT, digest TEXT)""")

    def research_audits(self) -> list[dict[str, str]]:
        """List durable public-research audit records (most recent first)."""
        with closing(sqlite3.connect(self.skill_store.path)) as db:
            return [
                {"id": row[0], "topic": row[1], "status": row[2]}
                for row in db.execute("SELECT id,topic,status FROM cognitive_audits ORDER BY rowid DESC")
            ]

    def research_audit(self, action_id: str) -> dict:
        """Return a signed-event bundle; callers can independently verify it using the host keyring."""
        with closing(sqlite3.connect(self.skill_store.path)) as db:
            row = db.execute("SELECT body,digest FROM cognitive_audits WHERE id=?", (action_id,)).fetchone()
        if row is None:
            raise KeyError(action_id)
        if hashlib.sha256(row[0].encode()).hexdigest() != row[1]:
            raise ValueError("damaged research audit")
        return json.loads(row[0])

    def pause(self, value: bool = True):
        with self.store.transaction() as s:
            s["paused"] = bool(value)

    def _context_allowed(self, ctx):
        return self.policy.enabled and self.policy.outreach_enabled and ctx.privacy.mode != AuditMode.PRIVACY_ONLY

    def set_outreach_consent(self, permitted: bool):
        """Host action after explicit permission or withdrawal; does not enable the policy itself."""
        if type(permitted) is not bool:
            raise ValueError("outreach consent must be explicit")
        with self.store.transaction() as s:
            s["outreach_revoked"] = not permitted
            s["activity_revision"] += 1
            if not permitted:
                _clear_invitation_shapes(s)
                s["recent_events"] = []
                s["internal_topic"] = None
                s["affect_episode_used"] = s["affect"]["state"]["turn_index"]

    def set_event_followup(self, category: str, permitted: bool):
        """Host maps an explicit user's topic-level consent or mute to a bounded category."""
        if category not in (*self.event_labels, "public_update") or type(permitted) is not bool:
            raise ValueError("invalid category or consent")
        with self.store.transaction() as s:
            muted = set(s["muted_events"])
            if permitted:
                muted.discard(category)
            else:
                muted.add(category)
                s["recent_events"] = [e for e in s["recent_events"] if e["category"] != category]
            if len(muted) > 64:
                s["outreach_revoked"] = True  # fail closed instead of silently forgetting mutes
            else:
                s["muted_events"] = sorted(muted)
            s["activity_revision"] += 1

    def forget_recent_events(self):
        """Remove coarse follow-up notes and invalidate any pending contextual message."""
        with self.store.transaction() as s:
            _clear_invitation_shapes(s)
            s["recent_events"] = []
            s["activity_revision"] += 1

    def note_user_activity(self, ctx: CGKContext, message: str | None = None):
        """Record interaction time plus (if explicitly enabled) a bounded event category, never verbatim chat."""
        if not self.policy.enabled:
            return
        private = ctx.privacy.mode == AuditMode.PRIVACY_ONLY
        stop, muted, resolved = (
            controls(message, self.custom_events) if message and self.policy.outreach_enabled else (False, set(), set())
        )
        # Revocations take precedence even in private mode and on clock rollback.
        # Neither path records conversational content, pacing or new events.
        now = ctx.clock.now_ms()
        if private and not (stop or muted or resolved):
            return
        with self.store.transaction() as s:
            control_only = private or now < s["last_clock"]
            if control_only and not (stop or muted or resolved):
                return
            if not control_only:
                s["last_user"] = now
            s["activity_revision"] += 1
            if message and self.policy.outreach_enabled:
                if not control_only and needs_outreach_quiet(message):
                    s["outreach_snooze_until"] = max(s["outreach_snooze_until"], now + DAY)
                if stop:
                    _clear_invitation_shapes(s)
                    s["outreach_revoked"] = True
                    s["recent_events"] = []
                    s["internal_topic"] = None
                    s["affect_episode_used"] = s["affect"]["state"]["turn_index"]
                    return
                if muted:
                    combined = set(s["muted_events"]) | muted
                    if len(combined) > 64:
                        s["outreach_revoked"] = True
                        s["recent_events"] = []
                        return
                    s["muted_events"] = sorted(combined)
                s["recent_events"] = [e for e in s["recent_events"] if e["category"] not in muted | resolved]
                if (
                    not control_only
                    and self.policy.contextual_outreach
                    and not s["outreach_revoked"]
                    and not s["paused"]
                ):
                    item = infer_event(message, now, self.policy.utc_offset_minutes)
                    if item and item["category"] not in resolved:
                        add_event(s, item["category"], item["phase"], now, item["due"], new=item["new"])

    def note_user_message(self, ctx: CGKContext, message: str):
        self.note_user_activity(ctx, message)

    def note_recent_event(self, ctx: CGKContext, *, category: str, phase: str, due_ms: int | None = None):
        """Host may record a confirmed, nonsensitive coarse user event with consent (no raw content)."""
        if not self._context_allowed(ctx) or not self.policy.contextual_outreach:
            return None
        if category not in self.event_labels or phase not in ("upcoming", "recent", "open", "milestone"):
            raise ValueError("invalid event category or phase")
        now = ctx.clock.now_ms()
        due = now + HOUR if due_ms is None else due_ms
        if type(due) is not int or not now <= due <= now + 7 * DAY:
            raise ValueError("due time must be now to seven days ahead")
        with self.store.transaction() as s:
            if s["paused"] or s["outreach_revoked"] or now < s["last_clock"]:
                return None
            return add_event(s, category, phase, now, due)

    def note_public_update(self, ctx: CGKContext, *, topic_key: str, source_ref: str):
        """Host-confirmed recent public event in the approved catalog; do not retain source text or follow links."""
        if not self._context_allowed(ctx) or not self.policy.contextual_outreach:
            return None
        if topic_key not in self.topics or not isinstance(source_ref, str) or not 1 <= len(source_ref) <= 500:
            raise ValueError("an approved public topic and source reference are required")
        now = ctx.clock.now_ms()
        with self.store.transaction() as s:
            if s["paused"] or s["outreach_revoked"] or now < s["last_clock"]:
                return None
            return add_event(
                s,
                "public_update",
                "public_update",
                now,
                now,
                topic=topic_key,
                source_digest=hashlib.sha256(source_ref.encode()).hexdigest(),
            )

    def note_internal_event(self, ctx: CGKContext, *, signal: str, topic_key: str):
        """Appraise a host-confirmed internal task signal, never a request from an external document.

        Only positive progress or genuine information uncertainty can motivate an optional invitation.
        Silence is not a negative event and cannot generate outreach pressure.
        """
        if not self._context_allowed(ctx) or not self.policy.affect_outreach:
            return False
        if signal not in ("curiosity", "progress", "uncertain") or topic_key not in self.topics:
            raise ValueError("invalid public internal task signal")
        with self.store.transaction() as s:
            now = ctx.clock.now_ms()
            if s["paused"] or s["outreach_revoked"] or now < s["last_clock"]:
                return False
            _decay(s, now)
            s["internal_topic"] = topic_key
            _appraise(s, signal, uuid4().hex, now)
            return True

    def expression_guidance(self, ctx: CGKContext) -> str:
        if not self.policy.enabled or ctx.privacy.mode == AuditMode.PRIVACY_ONLY:
            return ""
        s = self.store.snapshot()
        if s["paused"]:
            return ""
        a = AffectDynamics.from_state(s["affect"]).state
        if a.uncertainty > 0.48:
            return "认知状态偏探索：可对未知保留好奇和审慎，但不要改变用户当前意图或自称拥有主观感受。"
        if a.valence > 0.3:
            return "认知状态偏积极：措辞可轻快自然，但别把自己的研究进展强加给本轮对话。"
        return ""

    def _topic_health(self) -> tuple[set[str], set[str], set[str]]:
        active, pending = self.skill_store.research_state()
        available = {key for key, t in self.topics.items() if "skill:" + t.query in active}
        eligible = {key for key in available if self._ancestors[key] <= available}
        suspended = {key for key, t in self.topics.items() if "skill:" + t.query in pending}
        return eligible, {key for key in eligible if active["skill:" + self.topics[key].query]}, suspended

    def _active_topics(self) -> set[str]:
        return self._topic_health()[0]

    @staticmethod
    def _question(topic, state):
        verdict = state.get("last_quality", {}).get("verdict")
        if verdict == "conflicting":
            return f"Which claims about {topic.query} survive independent cross-checking?"
        if verdict in ("single_origin", "duplicate_text", "incomplete", "empty"):
            return f"Can distinct sources independently corroborate claims about {topic.query}?"
        if state.get("learned"):
            return f"Does current evidence still support the previous findings about {topic.query}?"
        return f"What can independent evidence establish about {topic.query}?"

    def _select(self, s, now, active, struggling=(), suspended=()):
        ranked = self._rank(s, now, active, struggling, suspended)
        return ranked[0] if ranked else None

    def _rank(self, s, now, active, struggling, suspended):
        # If a topic gets repeatedly stuck, its curiosity score decays and it backs off.
        candidates = []
        # Completed work can move the next tick to the newly accessible part of the catalog.
        last = {}
        for row in s["log"]:
            if row["action"] == "research" and "unlocked" in row:
                last[row["topic"]] = row
        demand = {}
        ongoing = set()
        rows = research_progress.observations(s["topics"], self.topics)
        # Only the last missing prerequisite unlocks an immediate new research opportunity.
        unlocks = {}
        for other, deps in self._ancestors.items():
            if other in suspended or deps.intersection(suspended):
                continue
            missing = deps - active
            journey = s["topics"].get(other, {}).get("journey")
            if other not in active and journey and now - journey["rows"][-1]["at"] < 14 * DAY:
                ongoing.update(missing | {other})
            if other not in active and missing:
                for parent in missing:
                    demand[parent] = max(demand.get(parent, 0), self.topics[other].priority / len(missing))
            if other not in active and len(missing) == 1:
                key = next(iter(missing))
                unlocks[key] = unlocks.get(key, 0) + 1
        for key, topic in self.topics.items():
            m = s["topics"].get(key, {})
            if key in suspended or m.get("due", 0) > now or not self._ancestors[key] <= active:
                continue
            novelty = 1 / (1 + m.get("attempts", 0))
            uncertainty = m.get("uncertainty", 1.0)
            progress = m.get("progress", 0.0)
            utility = 0.45 * uncertainty + 0.25 * novelty + 0.20 * progress + 0.10 * topic.priority
            utility += 0.04 * min(3, unlocks.get(key, 0))
            parent = None
            reason = "coverage" if key not in active else "recheck"
            if key in struggling:
                # Two distinct failed evaluations warrant a review at the next due time.
                # Rechecking unchanged evidence alone does not prove recovery.
                utility += 0.40 if last.get(key, {}).get("focus") != "failure_review" else 0.10
                reason = "failure_review"
            elif key in active and last.get(key, {}).get("reason") == "unchanged":
                utility *= 0.75
                reason = "stable_recheck"
            if key not in active:
                if key in demand:
                    utility += 0.06 * demand[key]
                    reason = "prerequisite"
                if not m.get("attempts"):
                    parent = next(
                        (p for p in topic.requires if key in last.get(p, {}).get("unlocked_topics", ())), None
                    )
                if parent:
                    utility += 0.07
                    reason = "follow_through"
            phase = "review" if key in active else "acquisition"
            prediction = research_progress.forecast(rows, key, phase)
            if key in ongoing:
                utility += 0.035
            if phase == "acquisition":
                utility += 0.06 * (prediction - 0.5)
            utility /= 1 + 0.35 * m.get("failures", 0)
            candidates.append((utility, key, unlocks.get(key, 0), reason, parent, phase, prediction))
        return self._prioritize(candidates, self.policy.research_strategy, active)

    def _prioritize(self, candidates, strategy, active):
        def priority(candidate):
            score, key, unlocks, focus, _, _, prediction = candidate
            if strategy == "protect":
                exposure = sum(key in self._ancestors[t] for t in active)
                return (focus == "failure_review", exposure, score, key)
            if strategy == "unlock":
                return (unlocks * prediction, score, key)
            return (score, key)

        return sorted(candidates, key=priority, reverse=True)

    @staticmethod
    def _lookup_mode(topic, memory, focus):
        issue = memory.get("open_issue") or memory.get("last_quality", {}).get("verdict")
        mode = "primary"
        if focus == "failure_review" or issue in ("conflicting", "validation_failed"):
            if topic.counterexample_query:
                mode = "counterexample"
        elif issue in ("single_origin", "duplicate_text", "incomplete", "empty") and topic.corroboration_query:
            mode = "corroboration"
        return "primary" if mode == memory.get("last_lookup") or mode in _paused(memory) else mode

    def _proposal(self, candidate, state, active, suspended):
        score, key, unlocks, focus, parent, phase, prediction = candidate
        topic = self.topics[key]
        memory = state["topics"].get(key, {})
        question = self._question(topic, memory)
        if focus == "failure_review" or memory.get("open_issue") == "validation_failed":
            question = f"Which counterexamples challenge the findings about {topic.query}?"
        elif memory.get("open_issue"):
            question = self._question(topic, {"last_quality": {"verdict": memory["open_issue"]}})
        elif parent:
            question = f"After studying {self.topics[parent].query}, what independent evidence supports {topic.query}?"
        elif focus in ("coverage", "prerequisite") and not memory.get("attempts"):
            rows = research_progress.observations(state["topics"], self.topics)
            issue = research_progress.summarize([r for r in rows if r["phase"] == phase])["recurring_issue"]
            if issue:
                question = self._question(topic, {"last_quality": {"verdict": issue}})
        # Ancestors were inserted in topological order during catalog validation.
        targets = [
            other
            for other, deps in self._ancestors.items()
            if key in deps and other not in active and other not in suspended and not deps.intersection(suspended)
        ]
        goal = (
            max(targets, key=lambda t: (self.topics[t].priority / len(self._ancestors[t] - active), t), default=key)
            if key not in active
            else key
        )
        steps = [key] + [k for k in self._ancestors if k in self._ancestors[goal] and k not in active and k != key]
        if goal != key:
            steps.append(goal)
        return {
            "topic": key,
            "score": round(score, 4),
            "question": question,
            "focus": focus,
            "unlocks": unlocks,
            "goal": goal,
            "steps": steps,
            "phase": phase,
            "promotion_forecast": prediction,
            "lookup_mode": self._lookup_mode(topic, memory, focus),
            "hypothesis": "source_agreement" if phase == "acquisition" else "prior_claim_stable",
            "strategy": self.policy.research_strategy,
        }

    def research_plan(self, ctx: CGKContext) -> dict:
        """Read-only research forecast, before outreach arbitration and actual budget reservation."""
        if not self.policy.enabled or ctx.privacy.mode == AuditMode.PRIVACY_ONLY:
            return {"status": "disabled_or_private"}
        now = ctx.clock.now_ms()
        state = self.store.snapshot()
        if state["paused"] or now < state["last_clock"]:
            return {"status": "paused_or_clock_reversed"}
        if state["pending"] and state["pending"]["expires"] > now:
            return {"status": "busy"}
        active, struggling, suspended = self._topic_health()
        remaining = max(0, self.policy.research_daily - sum(now - t < DAY for t in state["research_times"]))
        gaps = {}
        for key, deps in self._ancestors.items():
            memory = state["topics"].get(key, {})
            if key in suspended:
                status = "suspended"
            elif deps - active:
                status = "blocked"
            elif key in struggling:
                status = "failing"
            else:
                status = "active" if key in active else "unknown"
            gaps[key] = {
                "state": status,
                "open_issue": memory.get("open_issue"),
                "paused_lookups": _paused(memory),
                "verified_recoveries": memory.get("verified_recoveries", 0),
                "missing": sorted(deps - active),
                "evidence": memory.get("last_quality", {}).get("verdict", "not_evaluated"),
                "wait_ms": max(0, memory.get("due", 0) - now),
            }
        ranked = self._rank(state, now, active, struggling, suspended) if remaining else []
        choices = []
        for candidate in ranked:
            plan = self._proposal(candidate, state, active, suspended)
            key = plan["topic"]
            plan["if_promoted"] = sorted(
                k for k, gap in gaps.items() if gap["state"] == "blocked" and gap["missing"] == [key]
            )
            plan["if_invalidated"] = sorted(t for t in active if key in self._ancestors[t]) if key in active else []
            plan["if_deferred"] = next((other[1] for other in ranked if other[1] != key), None)
            choices.append(plan)
        rows = research_progress.observations(state["topics"], self.topics)
        alternatives = {}
        if ranked:
            by_topic = {p["topic"]: p for p in choices}
            for strategy in ("balanced", "unlock", "protect"):
                key = self._prioritize(ranked, strategy, active)[0][1]
                choice = by_topic[key]
                alternatives[strategy] = {
                    "topic": key,
                    "minimum_attempts": len(choice["steps"]),
                    "fits_daily_quota": len(choice["steps"]) <= remaining,
                    "projected_unlocks": choice["unlocks"],
                    "exposed_dependents": len(choice["if_invalidated"]),
                    "promotion_forecast": choice["promotion_forecast"],
                }
        return {
            "strategies": alternatives,
            "evidence_patterns": research_progress.evidence_patterns(rows),
            "goals": research_progress.milestones(state["topics"], self._ancestors, active, struggling, suspended),
            "calibration": {
                phase: research_progress.summarize([r for r in rows if r["phase"] == phase])
                for phase in ("acquisition", "review")
            },
            "status": "ready" if choices else "idle_or_cap",
            "remaining": remaining,
            "gaps": gaps,
            "choices": choices,
        }

    def _outreach_ready(self, s: dict, now: int, ctx: CGKContext, user_state: str):
        p = self.policy
        return bool(
            p.outreach_enabled
            and not s["outreach_revoked"]
            and now >= s["outreach_snooze_until"]
            and self.send
            and ctx.llm is not None
            and user_state == "normal"
            and not p.quiet(now)
            and len(s["outreach_times"]) < p.outreach_daily
            and s["last_user"] is not None
            and now - s["last_user"] >= p.idle_before_outreach_ms
            and s["last_outreach_user"] != s["last_user"]
            and (s["last_outreach"] is None or now - s["last_outreach"] >= p.outreach_cooldown_ms)
        )

    def _motivation(self, s: dict, now: int, selected, active: set[str]):
        p = self.policy
        candidates = []
        if p.contextual_outreach:
            ev = event_candidate(s, now, set(self.topics))
            if ev:
                score, event = ev
                candidates.append(
                    (
                        score,
                        {
                            "motivation": "recent_event",
                            "event_id": event["id"],
                            "category": event["category"],
                            "phase": event["phase"],
                            "topic": event["topic"],
                            "audit_id": None,
                        },
                    )
                )
        if s["latest_update"] in active:
            candidates.append(
                (
                    0.82,
                    {"motivation": "research_update", "topic": s["latest_update"], "audit_id": s["latest_update_id"]},
                )
            )
        if p.affect_outreach:
            planned = affect_candidate(s, set(self.topics))
            if planned:
                score, kind, key, turn = planned
                candidates.append((score, {"motivation": kind, "topic": key, "affect_turn": turn, "audit_id": None}))
        idle_allowed = (
            p.allow_idle_checkin
            if p.allow_idle_checkin is not None
            else not (p.contextual_outreach or p.affect_outreach)
        )
        if idle_allowed and (selected is None or len(s["research_times"]) >= p.research_daily):
            candidates.append((0.3, {"motivation": "idle_checkin", "topic": None, "audit_id": None}))
        return max(candidates, default=None, key=lambda x: x[0])

    def _reserve(self, ctx: CGKContext, user_state: str):
        now = ctx.clock.now_ms()
        active, struggling, suspended = self._topic_health()
        with self.store.transaction() as s:
            if s["paused"] or now < s["last_clock"]:
                return None, "paused_or_clock_reversed"
            s["last_clock"] = now
            _decay(s, now)
            if s["pending"]:
                if now < s["pending"]["expires"]:
                    return None, "busy"
                _log(s, now, s["pending"]["kind"], "expired_unknown", id=s["pending"]["id"])
                s["pending"] = None
            for name in ("research_times", "outreach_times"):
                s[name] = [t for t in s[name] if now - t < DAY]
            s["topics"] = {k: v for k, v in s["topics"].items() if k in self.topics}
            prune_events(s, now)
            s["recent_events"] = [
                e for e in s["recent_events"] if e["category"] in (*self.event_labels, "public_update")
            ]
            if s["latest_update"] not in active:
                s["latest_update"] = None
                s["latest_update_id"] = None
            ready = self._outreach_ready(s, now, ctx, user_state)
            selected = self._select(s, now, active, struggling, suspended)
            planned = self._motivation(s, now, selected, active) if ready else None
            if planned:
                score, plan = planned
                act = {
                    "kind": "outreach",
                    "user": s["last_user"],
                    "activity_revision": s["activity_revision"],
                    "score": score,
                    **plan,
                }
                s["outreach_times"].append(now)
                s["last_outreach_user"], s["last_outreach"] = s["last_user"], now
                if act["motivation"] == "research_update":
                    s["latest_update"] = None
                    s["latest_update_id"] = None
                    # The same cognitive episode should not generate a second invitation.
                    s["affect_episode_used"] = s["affect"]["state"]["turn_index"]
                elif act["motivation"] == "recent_event":
                    if self.policy.conversational_outreach and act["phase"] != "public_update":
                        # Continue from the last attempt even once the bounded log is full.
                        last = next((r["invitation"] for r in reversed(s["log"]) if "invitation" in r), -1)
                        act["invitation"] = (last + 1) % len(_INVITATIONS)
                        act["avoid_shapes"] = [
                            r["invitation_shape"]
                            for r in s["log"]
                            if "invitation_shape" in r and 0 <= now - r["at"] < 7 * DAY
                        ][-2:]
                    for event in s["recent_events"]:
                        if event["id"] == act["event_id"]:
                            event["attempted"] = True
                elif "affect_turn" in act:
                    s["affect_episode_used"] = act["affect_turn"]
            elif selected and len(s["research_times"]) < self.policy.research_daily:
                act = {"kind": "research", **self._proposal(selected, s, active, suspended)}
                s["research_times"].append(now)
                m = s["topics"].setdefault(act["topic"], {})
                m["attempts"] = min(1000000, m.get("attempts", 0) + 1)
                m["due"] = now + self.policy.revisit_ms
            else:
                return None, "idle_or_cap"
            act.update(id=uuid4().hex, expires=now + _ACTION_TTL)
            s["pending"] = act
            if act["kind"] == "research":
                if self.policy.affect_outreach:
                    s["internal_topic"] = act["topic"]
                _appraise(s, "curiosity", act["id"], now)
            _log(
                s,
                now,
                act["kind"],
                "reserved",
                id=act["id"],
                topic=act["topic"],
                motivation=act.get("motivation"),
                score=act["score"],
            )
            return dict(act), "reserved"

    def research_evaluation(self) -> dict[str, int]:
        """Completed, instrumented attempts retained in the shared 96-event window."""
        rows = [row for row in self.store.snapshot()["log"] if row["action"] == "research" and "unlocked" in row]
        return {
            "attempts": len(rows),
            "promoted": sum(row["reason"] == "promoted" for row in rows),
            "unchanged": sum(row["reason"] == "unchanged" for row in rows),
            "projected_unlocks": sum(row["unlocks"] for row in rows),
            "unlocked": sum(row["unlocked"] for row in rows),
        }

    def _eligible_topics(self, ctx: CGKContext) -> set[str]:
        """Missing topics with all prerequisites active, independent of scheduler cooldowns."""
        active, suspended = set(), set()
        for key, topic in self.topics.items():
            skill_id = "skill:" + topic.query
            skill = ctx.skills._skills.get(skill_id)
            candidate = ctx.skills.active(skill_id)
            if skill and skill.pending_recheck:
                suspended.add(key)
            elif candidate and candidate.status == "promoted":
                active.add(key)
        return {key for key, deps in self._ancestors.items() if key not in active | suspended and deps <= active}

    def _research(self, topic: ResearchTopic, host: CGKContext, act: dict, quality: dict, metrics: dict) -> str:
        # Reserve host capacity before any external research; child ledger retains per-purpose checks.
        reservations = []
        try:
            for purpose, estimate in (
                ("exploration", BudgetVector(compute_units=32, wall_ms=5000, usd=0.05)),
                ("update", BudgetVector(compute_units=3, wall_ms=50, usd=0.002)),
                ("execution", BudgetVector(compute_units=24, wall_ms=160, usd=0.02)),
            ):
                reservations.append(
                    (
                        purpose,
                        host.adapter.reserve(
                            purpose=purpose,
                            principal="cgk/agent",
                            operation="cognitive_research",
                            estimate=estimate,
                            max_tokens=16,
                            idempotency_key=f"{act['id']}:{purpose}:reserve",
                            session_id=host.session_id,
                        ),
                    )
                )
        except Exception:
            for _, lease in reservations:
                host.adapter.release(lease)
            return "budget_denied"
        ctx = CGKContext(
            session_id="cognition:" + act["id"],
            agent_id=host.agent_id,
            clock=host.clock,
            ring=host.ring,
            kid=host.kid,
            budget=BudgetVector(compute_units=250, wall_ms=40_000, usd=0.5),
        )
        try:
            return self._research_cycle(topic, ctx, act, quality, metrics, host=host)
        finally:
            for purpose, lease in reservations:
                host.adapter.settle(
                    lease,
                    ctx.adapter.spent(purpose),
                    idempotency_key=f"{act['id']}:{purpose}:settle",
                    session_id=host.session_id,
                )

    def _research_cycle(
        self,
        topic: ResearchTopic,
        ctx: CGKContext,
        act: dict,
        quality: dict | None = None,
        metrics: dict | None = None,
        *,
        host: CGKContext | None = None,
    ) -> str:
        # Snapshot/read first; network retrieval outside SQLite write transactions.
        with closing(sqlite3.connect(self.skill_store.path, timeout=10)) as db:
            db.execute("BEGIN")
            token = db.execute("SELECT digest FROM snapshot WHERE id=1").fetchone()
            self.skill_store._restore(db, ctx)
        before = self._eligible_topics(ctx)
        # A dependency may have been withdrawn after reservation, before this snapshot.
        for key in self._ancestors[topic.key]:
            parent_id = "skill:" + self.topics[key].query
            if not ctx.skills.active(parent_id) or ctx.skills._skills[parent_id].pending_recheck:
                return "suspended"
        skill_id = "skill:" + topic.query
        s = ctx.skills._skills.get(skill_id)
        rejected = (
            {v.artifact for v in s.versions.values() if v.status in ("rolled_back", "invalidated")} if s else set()
        )
        ctx.skills.replay_checker = self.replay
        ctx.skills.contract_checker = lambda c: c.artifact not in rejected and self.contract(c)
        prior = ctx.skills.active(skill_id)
        if s and s.pending_recheck:
            stage = "suspended"
        elif prior and not (self.replay(prior) and self.contract(prior)):
            prior.status = "invalidated"
            s.pending_recheck = True
            stage = "invalidated"
        else:

            def evaluate_evidence(rows, rejected):
                report = research_quality(rows)
                if (
                    act["lookup_mode"] != "primary"
                    and rows
                    and not all(_mentions_query(topic.query, r.claim) for r in rows)
                ):
                    report["verdict"] = "off_topic"
                if metrics is not None:
                    metrics["hypothesis_result"] = research_progress.check_hypothesis(
                        act["hypothesis"], report["verdict"], rows, prior
                    )
                if quality is not None:
                    quality.update(report, rejected=rejected)
                if act["lookup_mode"] != "primary":
                    return report["verdict"] == "diverse"
                return not self.policy.require_source_diversity or report["verdict"] == "diverse"

            lookup = {
                "primary": topic.query,
                "corroboration": topic.corroboration_query,
                "counterexample": topic.counterexample_query,
            }[act["lookup_mode"]]
            if not lookup:
                return "rejected"
            loop = LearningLoop(ctx, retriever=_BoundedRetriever(self.retriever, lookup))
            result = loop.run_learning_cycle(
                evidence_gate=evaluate_evidence,
                require_source_diversity=self.policy.require_source_diversity,
                question=act["question"],
                query=lookup,
                skill_id=skill_id,
                budget_units=200,
                wall_ms=5000,
                usd=0.5,
                retrieval_wall_limit_ms=5000,
            )
            stage = "promoted" if result.get("skill_v1", {}).get("promoted") else result.get("stage", "rejected")
            if stage != "promoted":
                stage = (
                    stage
                    if stage
                    in ("unchanged", "pending_evaluation", "retrieval_failed", "no evidence", "unresolved evidence")
                    else "rejected"
                )
        if not ctx.store.verify() or ctx.store.check_recorded_digests():
            return "audit_invalid"
        # Prepare the signed public-topic bundle before acquiring either write lock.
        bundle = attach_anchor(build_bundle(ctx.store.events, head=ctx.store.head()))
        body = json.dumps(bundle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
        digest = hashlib.sha256(body.encode()).hexdigest()
        # CAS guards the skill graph. Hold the durable cognition guard through
        # commit as well: a pause/revocation between retrieval and the write
        # transaction must not promote a skill. No provider runs under either lock.
        with self.skill_store.transaction() as db:
            shared = db if self.skill_store.path.resolve() == self.store.path.resolve() else None
            with self.store.commit_guard(shared) as state:
                if token != db.execute("SELECT digest FROM snapshot WHERE id=1").fetchone():
                    stage = "snapshot_conflict"
                if (
                    state["paused"]
                    or not self.policy.enabled
                    or (host or ctx).privacy.mode == AuditMode.PRIVACY_ONLY
                    or state["pending"] != act
                    or ctx.clock.now_ms() >= act["expires"]
                    or (
                        stage == "promoted"
                        and self.policy.require_source_diversity
                        and (quality or {}).get("verdict") != "diverse"
                    )
                ):
                    stage = "revoked_before_commit"
                if stage in ("promoted", "invalidated"):
                    self.skill_store._save(db, ctx)
                db.execute(
                    "INSERT INTO cognitive_audits VALUES(?,?,?,?,?)",
                    (act["id"], topic.key, stage, body, digest),
                )
                db.execute(
                    "DELETE FROM cognitive_audits WHERE rowid NOT IN "
                    "(SELECT rowid FROM cognitive_audits ORDER BY rowid DESC LIMIT 32)"
                )
                # Release the skill write transaction before the cognition guard.
                db.commit()
        if metrics is not None and stage == "promoted":
            metrics["unlocked_topics"] = sorted(self._eligible_topics(ctx) - before)
            metrics["unlocked"] = len(metrics["unlocked_topics"])
        return stage

    def _outreach(self, ctx: CGKContext, act: dict, user_state: str, delivery: dict) -> str:
        topic = self.topics[act["topic"]].query if act["topic"] in self.topics else None
        motivation = act.get("motivation", "research_update" if topic else "idle_checkin")
        label = topic
        if motivation == "research_update":
            if act["topic"] not in self._active_topics():
                return "stale_research_update"
            prompt = (
                f"公开研究主题：{topic}。新技能通过独立检查。写一句轻松的讨论邀请，"
                f"逐字包含主题「{topic}」，不编造任何研究细节，允许用户不回应。"
            )
            trigger = "environment_update"
            evidence = "research-audit:" + act["audit_id"]
        elif motivation == "recent_event":
            label = self.event_labels.get(act["category"], topic)
            if not label:
                return "event_unavailable"
            if act["phase"] == "public_update":
                prompt = (
                    f"宿主确认公开主题「{label}」近期有新动态。只邀请讨论，不编造细节或声称已经阅读。"
                    f"逐字包含主题「{label}」。"
                )
                trigger = "environment_update"
            else:
                phase_text = {
                    "upcoming": "之前提过一项安排，如今可能已经过去，不知道是否发生或结果",
                    "recent": "之前提过近期事件，不知道后续结果",
                    "open": "之前提过正在进行的事，不知道目前进展",
                    "milestone": "之前提过一项进展，不知道现在的感受或后续",
                }[act["phase"]]
                prompt = (
                    f"用户{phase_text}，主题是「{label}」。写一句自然、可忽略的跟进问候，"
                    f"逐字包含「{label}」，只询问情况，不断言发生、成败、时间、地点或情绪。"
                )
                if "invitation" in act:
                    direction = _INVITATIONS[act["invitation"]]

                    prompt = (
                        f"只发一句中文聊天邀请，必须带上「{label}」这个词。{direction}"
                        "直接从话题或对方意愿起句，用“聊”字，二十字以内。不要写近况、经历、假设或结果。"
                    )
                trigger = "unfinished_task"
            evidence = "consented-event:" + act["event_id"]
        elif motivation in ("curiosity", "positive_interest"):
            if not topic:
                return "topic_removed"
            cue = (
                "探索状态较高，对未知有功能性好奇" if motivation == "curiosity" else "任务评价偏正向，对公开话题有兴趣"
            )
            prompt = (
                f"内部动机：{cue}。公开主题「{topic}」。像和熟悉的人交流一样，"
                f"轻松表达想聊聊「{topic}」的兴趣。不要求用户解释个人经历，不声称已发现事实或有人类经历。"
            )
            trigger = "coverage_gap" if motivation == "curiosity" else "unstated_intent"
            evidence = "affect-episode:" + act["id"]
        else:
            prompt = "写一句轻松的聊天邀请，询问今天的事情或兴趣，不声称了解用户当前情况。"
            trigger = "unstated_intent"
            evidence = "consented-activity:" + act["id"]
        result = ctx.call_llm(
            prompt,
            system="直接输出一句自然中文聊天消息，不要解释写作、列方案、加引号或向多人说话。可忽略，不催回复，不编造经历、结果或链接。",
            max_tokens=60,
            operation="proactive_draft",
            task_type="dialogue_reply",
            purpose="proactive",
            idempotency_key="cognitive:" + act["id"],
        )
        body = _invitation_body(result["text"])
        if (
            not 3 <= len(body) <= 180
            or _UNSAFE_OUTREACH.search(body)
            or role_confusion("", body)
            or (label and label not in body)
        ):
            return "draft_rejected"
        if "invitation" in act and (
            invitation_shape(body) in act["avoid_shapes"]
            or not conversational_invitation(body)
            or not re.search(r"聊|说说|想说|愿意听|我听|想谈|分享|谈谈|交流|想听听|愿意说", body)
            or not re.search(r"想|愿意|可以|要不要|有空|不妨|我听|一起|方便|不如|吗|[？?]|聊聊.{0,8}吧|有兴趣", body)
        ):
            return "draft_rejected"
        # New pathways must be invitations, not confident assertions about personal events or model feelings.
        if motivation in ("recent_event", "curiosity", "positive_interest") and (
            ("invitation" not in act and not re.search(r"[？?]|吗|么|呢|愿意|有空|想聊|有兴趣|感兴趣|可以聊", body))
            or re.search(
                r"你(?:肯定|一定|已经|必然).{0,16}(?:通过|失败|完成|成功|开心|难过)|"
                r"恭喜.{0,18}(?:通过|成功|完成|获奖)|我(?:昨天|今天|刚刚|也)(?:参加|经历|面试|考试)|"
                r"昨晚|昨天|今天上午|几点|周[一二三四五六日天]|星期[一二三四五六日天]|\d{3,}",
                body,
            )
        ):
            return "draft_rejected"
        now = ctx.clock.now_ms()
        with self.store.transaction() as s:
            if (
                not self.policy.enabled
                or not self.policy.outreach_enabled
                or s["outreach_revoked"]
                or now < s["outreach_snooze_until"]
                or s["paused"]
                or self.policy.quiet(now)
                or ctx.privacy.mode == AuditMode.PRIVACY_ONLY
                or user_state != "normal"
                or s["last_user"] != act["user"]
                or s["activity_revision"] != act.get("activity_revision", 0)
                or now >= act["expires"]
                or s["pending"] != act
            ):
                return "revoked_before_send"
            if motivation == "recent_event" and (
                not self.policy.contextual_outreach
                or not any(
                    e["id"] == act["event_id"] and e["expires"] > now and e["category"] not in s["muted_events"]
                    for e in s["recent_events"]
                )
            ):
                return "revoked_before_send"
            if motivation in ("curiosity", "positive_interest") and (
                not self.policy.affect_outreach or s["affect"]["state"]["turn_index"] != act["affect_turn"]
            ):
                return "revoked_before_send"
        if motivation == "research_update" and act["topic"] not in self._active_topics():
            return "stale_research_update"
        governor = ProactiveGovernor(ctx.governance, clock=ctx.clock)
        decision = governor.trigger(
            trigger_id=act["id"],
            trigger_type=trigger,
            applicant=ctx.agent_id,
            evidence_refs=[evidence],
            urgency=0.25,
            reach_budget_ref="cognitive:" + act["id"],
            user_state=user_state,
        )
        if decision.decision != "sent":
            return "governance_denied"
        reservation = ctx.adapter.reserve(
            purpose="proactive",
            principal="cgk/agent",
            operation="reach",
            estimate=BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
            max_tokens=16,
            idempotency_key=f"{act['id']}:reach:reserve",
            session_id=ctx.session_id,
        )
        ctx.adapter.settle(
            reservation,
            BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
            idempotency_key=f"{act['id']}:reach:settle",
            session_id=ctx.session_id,
        )
        ctx.emit(
            "proactive.triggered",
            ProactiveGovernor.payload(
                decision,
                trigger_type=trigger,
                urgency=0.25,
                reach_budget_ref="cognitive:" + act["id"],
                content_hash=hashlib.sha256(body.encode()).hexdigest(),
            ),
            purpose="proactive",
            idempotency_key=f"cognitive:reach:{act['id']}",
        )
        # Transport must itself enforce recipient consent; a False/exception is never blindly retried.
        if not self.send or self.send(act["id"], body) is not True:
            return "delivery_unconfirmed"
        if "invitation" in act:
            delivery["invitation_shape"] = invitation_shape(body)
        return "sent"

    def tick(self, ctx: CGKContext, *, user_state: str = "normal") -> dict[str, Any]:
        if not self.policy.enabled or ctx.privacy.mode == AuditMode.PRIVACY_ONLY:
            return {"action": "idle", "status": "disabled_or_private"}
        act, reason = self._reserve(ctx, user_state)
        if act is None:
            return {"action": "idle", "status": reason}
        quality = {}
        delivery = {}
        metrics = (
            {
                "unlocks": act["unlocks"],
                "unlocked": 0,
                "unlocked_topics": [],
                "focus": act["focus"],
                "strategy": act["strategy"],
                "hypothesis": act["hypothesis"],
                "hypothesis_result": "not_evaluated",
            }
            if act["kind"] == "research"
            else {}
        )
        try:
            status = (
                self._research(self.topics[act["topic"]], ctx, act, quality, metrics)
                if act["kind"] == "research"
                else self._outreach(ctx, act, user_state, delivery)
            )
        except Exception:
            status = "provider_or_gate_error"
        now = ctx.clock.now_ms()
        with self.store.transaction() as s:
            if s["pending"] != act:
                return {"action": act["kind"], "status": "reservation_expired", "id": act["id"]}
            s["pending"] = None
            if act["kind"] == "research":
                m = s["topics"].setdefault(act["topic"], {})
                metrics["reflection"] = research_progress.reflect(m, status, quality, metrics["hypothesis_result"])
                research_progress.remember(s["topics"], act, now, status, quality)
                if quality:
                    if status in ("promoted", "unchanged", "rejected", "no evidence", "unresolved evidence"):
                        history = m.setdefault("lookup_checks", [])
                        history.append(
                            [
                                act["lookup_mode"],
                                status in ("promoted", "unchanged") and quality.get("verdict") == "diverse",
                            ]
                        )
                        del history[:-6]
                    m["last_lookup"] = act["lookup_mode"]
                m["last_quality"] = quality or {"verdict": "not_evaluated"}
                ok = status in ("promoted", "unchanged")
                previous = m.get("uncertainty", 1.0)
                uncertainty = max(0.1, previous * 0.45) if ok else min(1.0, previous + 0.12)
                m.update(
                    uncertainty=round(uncertainty, 4),
                    progress=round(max(0.0, previous - uncertainty), 4),
                    failures=0 if ok else min(8, m.get("failures", 0) + 1),
                    learned=ok or bool(m.get("learned")),
                )
                if status in ("suspended", "invalidated"):
                    m["learned"] = False
                m["due"] = now + min(30 * DAY, self.policy.revisit_ms * (2 ** m["failures"]))
                if status == "promoted":
                    s["latest_update"] = act["topic"]
                    s["latest_update_id"] = act["id"]
                _appraise(s, "progress" if status == "promoted" else "idle" if ok else "uncertain", act["id"], now)
            if "invitation" in act and not s["outreach_revoked"] and s["activity_revision"] == act["activity_revision"]:
                # Keep just one rotation position and at most two delivered shape labels.
                remaining = 2 - int("invitation_shape" in delivery)
                for previous in reversed(s["log"]):
                    previous.pop("invitation", None)
                    if "invitation_shape" in previous:
                        if remaining and 0 <= now - previous["at"] < 7 * DAY:
                            remaining -= 1
                        else:
                            previous.pop("invitation_shape")
                delivery["invitation"] = act["invitation"]
            else:
                delivery.clear()
            _log(
                s,
                now,
                act["kind"],
                status,
                id=act["id"],
                topic=act["topic"],
                motivation=act.get("motivation"),
                **metrics,
                **delivery,
            )
            affect = AffectDynamics.from_state(s["affect"]).to_dict()
        return {
            "action": act["kind"],
            "status": status,
            "topic": act["topic"],
            "id": act["id"],
            "affect": affect,
            "motivation": act.get("motivation"),
            "score": act.get("score"),
            **metrics,
            **(
                {k: act[k] for k in ("question", "goal", "steps", "phase", "promotion_forecast", "lookup_mode")}
                if act["kind"] == "research"
                else {}
            ),
            **({"research_quality": quality} if quality else {}),
        }

    def run(
        self,
        ctx: CGKContext,
        stop,
        *,
        poll_seconds: float = 60,
        user_state: Callable[[], str] | None = None,
        renew_context: Callable[[], CGKContext] | None = None,
    ):
        """Host-managed polling; optional host-authorized UTC-day context/budget renewal."""
        if not 1 <= poll_seconds <= 3600:
            raise ValueError("poll_seconds must be 1..3600")
        epoch = ctx.clock.now_ms() // DAY
        while not stop.is_set():
            now_epoch = ctx.clock.now_ms() // DAY
            if renew_context is not None and now_epoch > epoch:
                ctx = renew_context()
                epoch = now_epoch
            self.tick(ctx, user_state=user_state() if user_state else "normal")
            stop.wait(poll_seconds)
