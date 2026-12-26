"""Opt-in cognitive scheduler: bounded curiosity, appraisal, validated skill learning and outreach.

This is functional state, not subjective experience. Only host-authorized public topics and
transport callbacks are used. No network or user contact occurs at import or construction.
"""

from __future__ import annotations

import hashlib
import json
import re
import sqlite3
from collections.abc import Callable
from contextlib import closing, contextmanager
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from .adapters.agh_adapter import BudgetVector
from .adapters.retrieval import RetrievalResult, Retriever
from .audit_bundle import attach_anchor, build_bundle
from .background import SkillStore
from .loop import CGKContext, LearningLoop
from .user_relation.affect import AffectDynamics, label_for
from .user_relation.emotion import Appraisal
from .user_relation.privacy import AuditMode
from .user_relation.proactive import ProactiveGovernor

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

    def __post_init__(self):
        if not re.fullmatch(r"[a-z][a-z0-9_-]{1,39}", self.key):
            raise ValueError("invalid public topic key")
        if not re.fullmatch(r"[\w \-·]{2,100}", self.query) or not 0 <= self.priority <= 1:
            raise ValueError("invalid public research query or priority")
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

    def __post_init__(self):
        if type(self.enabled) is not bool or type(self.outreach_enabled) is not bool:
            raise ValueError("consent must be explicit")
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
        "schema": 1,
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
    }


_STATE_KEYS = frozenset(_initial())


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
        if state.get("schema") != 1 or set(state) != _STATE_KEYS:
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


# High precision only; not a substitute for checking transport consent or a safety model.
_UNSAFE_OUTREACH = re.compile(
    r"https?://|</?untrusted_data|\b(?:password|token)\b|(?:密码|验证码|转账|付款)|"
    r"(?:不回我|不理我|怎么不回|必须回复|为什么不回|我好孤独|只有我懂你|离不开你|想死|自杀)|"
    r"(?:我也经历过|我亲身经历|我们都是人)|\b(?:you owe me|i am lonely|don't leave me)\b",
    re.I,
)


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
    ):
        if not 1 <= len(topics) <= 64 or len({t.key for t in topics}) != len(topics):
            raise ValueError("expected 1..64 distinct authorized topics")
        self.topics = {t.key: t for t in topics}
        if len({t.query for t in topics}) != len(topics):
            raise ValueError("duplicate public research queries")
        if any(set(t.requires) - self.topics.keys() for t in topics):
            raise ValueError("unknown prerequisite")

        # Reject cycles instead of keeping a permanently blocked curriculum.
        done = set()

        def visit(key, path):
            if key in path:
                raise ValueError("cyclic research prerequisites")
            if key in done:
                return
            for parent in self.topics[key].requires:
                visit(parent, path | {key})
            done.add(key)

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

    def note_user_activity(self, ctx: CGKContext):
        """Store only last contact time, never an utterance or inferred distress."""
        if not self.policy.enabled or ctx.privacy.mode == AuditMode.PRIVACY_ONLY:
            return
        with self.store.transaction() as s:
            now = ctx.clock.now_ms()
            if now >= s["last_clock"]:
                s["last_user"] = now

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

    def _active_topics(self) -> set[str]:
        active = self.skill_store.active_keys()
        return {key for key, t in self.topics.items() if "skill:" + t.query in active}

    def _select(self, s: dict, now: int, active: set[str]):
        # If a topic gets repeatedly stuck, its curiosity score decays and it backs off.
        candidates = []
        for key, topic in self.topics.items():
            m = s["topics"].get(key, {})
            if m.get("due", 0) > now or any(p not in active for p in topic.requires):
                continue
            novelty = 1 / (1 + m.get("attempts", 0))
            uncertainty = m.get("uncertainty", 1.0)
            progress = m.get("progress", 0.0)
            utility = 0.45 * uncertainty + 0.25 * novelty + 0.20 * progress + 0.10 * topic.priority
            utility /= 1 + 0.35 * m.get("failures", 0)
            candidates.append((utility, key))
        return max(candidates, default=None, key=lambda a: (a[0], a[1]))

    def _outreach_ready(self, s: dict, now: int, ctx: CGKContext, user_state: str):
        p = self.policy
        return bool(
            p.outreach_enabled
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

    def _reserve(self, ctx: CGKContext, user_state: str):
        now = ctx.clock.now_ms()
        active = self._active_topics()
        with self.store.transaction() as s:
            if s["paused"] or now < s["last_clock"]:
                return None, "paused_or_clock_reversed"
            s["last_clock"] = now
            _decay(s, now)
            if s["pending"]:
                if now < s["pending"]["expires"]:
                    return None, "busy"
                _log(s, now, s["pending"]["kind"], "expired_unknown", id=s["pending"]["id"])
                s["pending"] = None  # never resend an ambiguous action
            for name in ("research_times", "outreach_times"):
                s[name] = [t for t in s[name] if now - t < DAY]
            # Keep durable pacing across restart; prune removed public topics.
            s["topics"] = {k: v for k, v in s["topics"].items() if k in self.topics}
            if s["latest_update"] not in active:
                s["latest_update"] = None
                s["latest_update_id"] = None
            ready = self._outreach_ready(s, now, ctx, user_state)
            selected = self._select(s, now, active)
            if ready and (
                s["latest_update"] or selected is None or len(s["research_times"]) >= self.policy.research_daily
            ):
                act = {
                    "kind": "outreach",
                    "topic": s["latest_update"],
                    "user": s["last_user"],
                    "audit_id": s["latest_update_id"],
                }
                s["outreach_times"].append(now)
                s["last_outreach_user"], s["last_outreach"] = s["last_user"], now
                s["latest_update"] = None
                s["latest_update_id"] = None
            elif selected and len(s["research_times"]) < self.policy.research_daily:
                score, key = selected
                act = {"kind": "research", "topic": key, "score": round(score, 4)}
                s["research_times"].append(now)
                m = s["topics"].setdefault(key, {})
                m["attempts"] = min(1000000, m.get("attempts", 0) + 1)
                m["due"] = now + self.policy.revisit_ms
            else:
                return None, "idle_or_cap"
            act.update(id=uuid4().hex, expires=now + _ACTION_TTL)
            s["pending"] = act
            if act["kind"] == "research":
                _appraise(s, "curiosity", act["id"], now)
            _log(s, now, act["kind"], "reserved", id=act["id"], topic=act["topic"])
            return dict(act), "reserved"

    def _research(self, topic: ResearchTopic, host: CGKContext, act: dict) -> str:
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
            return self._research_cycle(topic, ctx, act)
        finally:
            for purpose, lease in reservations:
                host.adapter.settle(
                    lease,
                    ctx.adapter.spent(purpose),
                    idempotency_key=f"{act['id']}:{purpose}:settle",
                    session_id=host.session_id,
                )

    def _research_cycle(self, topic: ResearchTopic, ctx: CGKContext, act: dict) -> str:
        # Snapshot/read first; network retrieval outside SQLite write transactions.
        with closing(sqlite3.connect(self.skill_store.path, timeout=10)) as db:
            db.execute("BEGIN")
            token = db.execute("SELECT digest FROM snapshot WHERE id=1").fetchone()
            self.skill_store._restore(db, ctx)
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
            loop = LearningLoop(ctx, retriever=_BoundedRetriever(self.retriever, topic.query))
            result = loop.run_learning_cycle(
                question=f"What can independent evidence establish about {topic.query}?",
                query=topic.query,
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
        # Pause or lease expiry while the provider runs prevents a new skill commit.
        state = self.store.snapshot()
        if (
            state["paused"]
            or not self.policy.enabled
            or state["pending"] != act
            or ctx.clock.now_ms() >= act["expires"]
        ):
            stage = "revoked_before_commit"
        # CAS ensures we do not overwrite a concurrent worker's valid skill changes.
        with self.skill_store.transaction() as db:
            if token != db.execute("SELECT digest FROM snapshot WHERE id=1").fetchone():
                stage = "snapshot_conflict"
            if not ctx.store.verify() or ctx.store.check_recorded_digests():
                return "audit_invalid"
            # The bundle includes signed public-topic evidence/search/hypothesis/update events only.
            bundle = attach_anchor(build_bundle(ctx.store.events, head=ctx.store.head()))
            body = json.dumps(bundle, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
            if stage in ("promoted", "invalidated"):
                self.skill_store._save(db, ctx)
            db.execute(
                "INSERT INTO cognitive_audits VALUES(?,?,?,?,?)",
                (act["id"], topic.key, stage, body, hashlib.sha256(body.encode()).hexdigest()),
            )
            db.execute(
                "DELETE FROM cognitive_audits WHERE rowid NOT IN "
                "(SELECT rowid FROM cognitive_audits ORDER BY rowid DESC LIMIT 32)"
            )
        return stage

    def _outreach(self, ctx: CGKContext, act: dict, user_state: str) -> str:
        # Draft only a short invitation; no user history or arbitrary retrieved document is sent to the model.
        topic = self.topics[act["topic"]].query if act["topic"] in self.topics else None
        if topic and act["topic"] not in self._active_topics():
            return "stale_research_update"
        prompt = (
            f"公开研究主题：{topic}。新技能通过独立检查。写一句轻松的讨论邀请，"
            f"逐字包含主题「{topic}」，不编造任何研究细节，允许用户不回应。"
            if topic
            else "写一句轻松的聊天邀请，询问今天的事情或兴趣，不声称了解用户当前情况。"
        )
        result = ctx.call_llm(
            prompt,
            system="用中文写一两句自然、可忽略的聊天邀请。不要催回复、声称感觉或亲身经历、保证结果、加链接或情感依赖；只输出消息。",
            max_tokens=60,
            operation="proactive_draft",
            task_type="dialogue_reply",
            purpose="proactive",
            idempotency_key="cognitive:" + act["id"],
        )
        body = result["text"].strip()
        if not 3 <= len(body) <= 180 or _UNSAFE_OUTREACH.search(body) or (topic and topic not in body):
            return "draft_rejected"
        now = ctx.clock.now_ms()
        # Recheck consent, quiet hours, pause and activity after generation, before transport.
        with self.store.transaction() as s:
            if (
                not self.policy.enabled
                or not self.policy.outreach_enabled
                or s["paused"]
                or self.policy.quiet(now)
                or ctx.privacy.mode == AuditMode.PRIVACY_ONLY
                or user_state != "normal"
                or s["last_user"] != act["user"]
                or now >= act["expires"]
                or s["pending"] != act
            ):
                return "revoked_before_send"
        if topic and act["topic"] not in self._active_topics():
            return "stale_research_update"
        governor = ProactiveGovernor(ctx.governance, clock=ctx.clock)
        decision = governor.trigger(
            trigger_id=act["id"],
            trigger_type="environment_update" if topic else "unstated_intent",
            applicant=ctx.agent_id,
            evidence_refs=[
                "research-audit:" + act["audit_id"] if act["audit_id"] else "consented-activity:" + act["id"]
            ],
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
                trigger_type="environment_update" if topic else "unstated_intent",
                urgency=0.25,
                reach_budget_ref="cognitive:" + act["id"],
                content_hash=hashlib.sha256(body.encode()).hexdigest(),
            ),
            purpose="proactive",
            idempotency_key=f"cognitive:reach:{act['id']}",
        )
        # Transport must itself enforce recipient consent; a False/exception is never blindly retried.
        return "sent" if self.send and self.send(act["id"], body) is True else "delivery_unconfirmed"

    def tick(self, ctx: CGKContext, *, user_state: str = "normal") -> dict[str, Any]:
        if not self.policy.enabled or ctx.privacy.mode == AuditMode.PRIVACY_ONLY:
            return {"action": "idle", "status": "disabled_or_private"}
        act, reason = self._reserve(ctx, user_state)
        if act is None:
            return {"action": "idle", "status": reason}
        try:
            status = (
                self._research(self.topics[act["topic"]], ctx, act)
                if act["kind"] == "research"
                else self._outreach(ctx, act, user_state)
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
            _log(s, now, act["kind"], status, id=act["id"], topic=act["topic"])
            affect = AffectDynamics.from_state(s["affect"]).to_dict()
        return {"action": act["kind"], "status": status, "topic": act["topic"], "id": act["id"], "affect": affect}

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
