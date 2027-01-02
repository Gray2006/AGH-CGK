"""Typed, consent-scoped affect timeline. No raw messages or inferred diagnosis."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..runtime.budget import LeaseConflict, _identifier, _integer


@dataclass(frozen=True)
class AffectObservation:
    event_id: str
    scope: str
    subject: str
    role: str
    source: str
    effective_ms: int
    recorded_ms: int
    emotions: tuple[tuple[str, int], ...]
    intent: str
    confirmed: bool

    def __post_init__(self):
        for value in (self.event_id, self.scope, self.subject, self.source):
            _identifier(value)
        if self.role not in ("person", "assistant_simulation"):
            raise ValueError("unknown emotion ownership")
        if self.intent not in ("listen", "advice", "celebrate", "discuss", "unresolved"):
            raise ValueError("unknown dialogue intent")
        for x in (self.effective_ms, self.recorded_ms):
            _integer(x)
        if type(self.confirmed) is not bool or type(self.emotions) is not tuple or len(self.emotions) > 8:
            raise ValueError("invalid observation")
        labels = []
        for pair in self.emotions:
            if type(pair) is not tuple or len(pair) != 2:
                raise ValueError("typed emotion pair required")
            name, intensity = pair
            if name not in (
                "joy",
                "sadness",
                "anger",
                "fear",
                "anxiety",
                "envy",
                "gratitude",
                "relief",
                "pride",
                "shame",
                "guilt",
                "frustration",
                "disappointment",
                "surprise",
                "curiosity",
                "confusion",
                "calm",
                "loneliness",
                "fatigue",
                "hope",
                "concern",
                "affection",
                "embarrassment",
                "excitement",
                "neutral",
            ):
                raise ValueError("canonical emotion label required")
            _integer(intensity)
            if intensity > 10000:
                raise ValueError("intensity outside basis points")
            labels.append(name)
        if len(labels) != len(set(labels)):
            raise ValueError("duplicate emotion label")


@dataclass(frozen=True)
class AffectTransition:
    """Explicitly linked direct reports within a single host-owned episode.

    A link is the host's verification that the speaker described a change in
    the same situation, not a guess inferred from a later message.
    """

    observation: AffectObservation
    context: str
    episode: str
    previous: str | None = None

    def __post_init__(self):
        if type(self.observation) is not AffectObservation:
            raise ValueError("typed observation required")
        if not self.observation.confirmed or self.observation.role != "person":
            raise ValueError("only confirmed person reports may form transitions")
        for value in (self.context, self.episode):
            _identifier(value)
        if self.previous is not None:
            _identifier(self.previous)
            if self.previous == self.observation.event_id:
                raise ValueError("transition cannot replace itself")


class AffectTimeline:
    """Separate host-authenticated person and simulated-expression states.

    Observing the assistant's expression state cannot establish a person's
    feelings. Candidate inferences are never promoted by repetition. A
    source revision supersedes only its own chain. Contradictions abstain.
    No source text is persisted; host is responsible for authorizing storage.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS affect_events(
                event_id TEXT PRIMARY KEY,scope TEXT NOT NULL,subject TEXT NOT NULL,role TEXT NOT NULL,
                source TEXT NOT NULL,effective_ms INTEGER NOT NULL,recorded_ms INTEGER NOT NULL,
                emotions TEXT NOT NULL,intent TEXT NOT NULL,confirmed INTEGER NOT NULL,
                UNIQUE(scope,subject,role,source,effective_ms,confirmed))""")
            db.execute("""CREATE TABLE IF NOT EXISTS affect_revoked(
                scope TEXT,subject TEXT,role TEXT,source TEXT,PRIMARY KEY(scope,subject,role,source))""")
            db.execute("""CREATE INDEX IF NOT EXISTS affect_current
                ON affect_events(scope,subject,role,effective_ms,recorded_ms)""")
            db.execute("""CREATE TABLE IF NOT EXISTS affect_transitions(
                event_id TEXT PRIMARY KEY,scope TEXT NOT NULL,subject TEXT NOT NULL,
                context TEXT NOT NULL,episode TEXT NOT NULL,source TEXT NOT NULL,
                effective_ms INTEGER NOT NULL,recorded_ms INTEGER NOT NULL,
                previous TEXT,emotions TEXT,intent TEXT,withdrawn INTEGER NOT NULL DEFAULT 0)""")
            db.execute("""CREATE INDEX IF NOT EXISTS affect_transition_current
                ON affect_transitions(scope,subject,context,episode,effective_ms,recorded_ms)""")
            db.execute("""CREATE INDEX IF NOT EXISTS affect_transition_previous
                ON affect_transitions(previous,effective_ms,recorded_ms)""")
            db.execute("""CREATE INDEX IF NOT EXISTS affect_transition_source
                ON affect_transitions(scope,subject,source)""")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def record(self, observation: AffectObservation, *, consent: bool):
        if consent is not True or type(observation) is not AffectObservation:
            raise PermissionError("explicit consent and typed event required")
        row = (
            observation.event_id,
            observation.scope,
            observation.subject,
            observation.role,
            observation.source,
            observation.effective_ms,
            observation.recorded_ms,
            json.dumps(sorted(observation.emotions), ensure_ascii=False, separators=(",", ":")),
            observation.intent,
            int(observation.confirmed),
        )
        with self._db() as db:
            if db.execute(
                "SELECT 1 FROM affect_revoked WHERE scope=? AND subject=? AND role=? AND source=?", row[1:5]
            ).fetchone():
                raise LeaseConflict("withdrawn affect source")
            old = db.execute("SELECT * FROM affect_events WHERE event_id=?", (row[0],)).fetchone()
            if old is not None:
                if old != row:
                    raise LeaseConflict("event identity conflict")
                return False
            try:
                db.execute("INSERT INTO affect_events VALUES(?,?,?,?,?,?,?,?,?,?)", row)
            except sqlite3.IntegrityError as exc:
                raise LeaseConflict("conflicting source revision") from exc
            return True

    def withdraw(self, scope, subject, role, source, *, consent: bool):
        if consent is not True:
            raise PermissionError("explicit consent required")
        for value in (scope, subject, source):
            _identifier(value)
        if role not in ("person", "assistant_simulation"):
            raise ValueError("unknown ownership")
        key = (scope, subject, role, source)
        with self._db() as db:
            db.execute("INSERT OR IGNORE INTO affect_revoked VALUES(?,?,?,?)", key)
            removed = db.execute(
                "DELETE FROM affect_events WHERE scope=? AND subject=? AND role=? AND source=?", key
            ).rowcount
            if role == "person":
                # Preserve only structural tombstones so linked predecessor
                # moods cannot silently reappear after a later report is removed.
                removed += db.execute(
                    """UPDATE affect_transitions SET emotions=NULL,intent=NULL,withdrawn=1
                    WHERE scope=? AND subject=? AND source=? AND withdrawn=0""",
                    (scope, subject, source),
                ).rowcount
            return removed

    def record_transition(self, transition: AffectTransition, *, consent: bool):
        if consent is not True or type(transition) is not AffectTransition:
            raise PermissionError("explicit scoped direct report required")
        event = transition.observation
        row = (
            event.event_id,
            event.scope,
            event.subject,
            transition.context,
            transition.episode,
            event.source,
            event.effective_ms,
            event.recorded_ms,
            transition.previous,
            json.dumps(sorted(event.emotions), ensure_ascii=False, separators=(",", ":")),
            event.intent,
            0,
        )
        with self._db() as db:
            if db.execute(
                "SELECT 1 FROM affect_revoked WHERE scope=? AND subject=? AND role='person' AND source=?",
                (event.scope, event.subject, event.source),
            ).fetchone():
                raise LeaseConflict("withdrawn affect source")
            old = db.execute("SELECT * FROM affect_transitions WHERE event_id=?", (event.event_id,)).fetchone()
            if old is not None:
                if old != row:
                    raise LeaseConflict("transition identity conflict")
                return False
            if transition.previous is not None:
                p = db.execute(
                    """SELECT scope,subject,context,episode,effective_ms,recorded_ms,withdrawn
                    FROM affect_transitions WHERE event_id=?""",
                    (transition.previous,),
                ).fetchone()
                if (
                    p is None
                    or tuple(p[:4]) != row[1:5]
                    or p[6]
                    or p[4] >= event.effective_ms
                    or p[5] > event.recorded_ms
                ):
                    raise LeaseConflict("previous report must be known, earlier and in the same episode")
            db.execute("INSERT INTO affect_transitions VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", row)
            return True

    def current_transition(self, scope, subject, context, episode, *, effective_ms, known_ms, max_age_ms):
        """Read explicit episode heads as of both times; branches may conflict.

        Older linked states are never fallback values merely because a newer
        head expired or was withdrawn. Independent reports must agree.
        """
        with self._db() as db:
            return self._current_transition_in_db(
                db,
                scope,
                subject,
                context,
                episode,
                effective_ms=effective_ms,
                known_ms=known_ms,
                max_age_ms=max_age_ms,
            )

    @staticmethod
    def _current_transition_in_db(db, scope, subject, context, episode, *, effective_ms, known_ms, max_age_ms):
        for value in (scope, subject, context, episode):
            _identifier(value)
        for value in (effective_ms, known_ms, max_age_ms):
            _integer(value)
        empty = {
            "state": "unknown",
            "role": "person",
            "subject": subject,
            "emotions": (),
            "intent": "unresolved",
            "evidence": (),
        }
        rows = tuple(
            db.execute(
                """SELECT a.event_id,a.effective_ms,a.emotions,a.intent,a.withdrawn
            FROM affect_transitions a
            WHERE a.scope=? AND a.subject=? AND a.context=? AND a.episode=?
            AND a.effective_ms<=? AND a.recorded_ms<=?
            AND NOT EXISTS (SELECT 1 FROM affect_transitions b WHERE b.previous=a.event_id
                AND b.effective_ms<=? AND b.recorded_ms<=?)
            ORDER BY a.event_id LIMIT 65""",
                (scope, subject, context, episode, effective_ms, known_ms, effective_ms, known_ms),
            )
        )
        if len(rows) > 64:
            return {**empty, "state": "deferred"}
        fresh = [r for r in rows if effective_ms - r[1] <= max_age_ms]
        if not fresh or any(r[4] for r in fresh):
            return empty
        if len({(r[2], r[3]) for r in fresh}) != 1:
            return {**empty, "state": "conflict"}
        return {
            **empty,
            "state": "resolved",
            "emotions": tuple(tuple(v) for v in json.loads(fresh[0][2])),
            "intent": fresh[0][3],
            "evidence": tuple(r[0] for r in fresh),
        }

    def current(self, scope, subject, role, *, effective_ms, known_ms, max_age_ms):
        for value in (scope, subject):
            _identifier(value)
        if role not in ("person", "assistant_simulation"):
            raise ValueError("unknown ownership")
        for value in (effective_ms, known_ms, max_age_ms):
            _integer(value)
        with self._db() as db:
            rows = tuple(
                db.execute(
                    """SELECT source,effective_ms,emotions,intent FROM affect_events
                WHERE scope=? AND subject=? AND role=? AND confirmed=1 AND effective_ms<=? AND recorded_ms<=?
                ORDER BY effective_ms DESC,recorded_ms DESC,event_id""",
                    (scope, subject, role, effective_ms, known_ms),
                )
            )
        latest = {}
        for source, at, mood, intent in rows:
            latest.setdefault(source, (at, mood, intent))
        fresh = [(mood, intent) for at, mood, intent in latest.values() if effective_ms - at <= max_age_ms]
        if not fresh:
            return {"state": "unknown", "role": role, "subject": subject, "emotions": (), "intent": "unresolved"}
        if len(set(fresh)) != 1:
            return {"state": "conflict", "role": role, "subject": subject, "emotions": (), "intent": "unresolved"}
        mood, intent = fresh[0]
        return {
            "state": "resolved",
            "role": role,
            "subject": subject,
            "emotions": tuple(tuple(v) for v in json.loads(mood)),
            "intent": intent,
        }


def response_guidance(person_state, *, speaker: str, humor_opt_in: bool, no_humor: bool = False):
    """Small host hint; no fake emotion or universal naturalness score."""
    _identifier(speaker)
    if type(humor_opt_in) is not bool or type(no_humor) is not bool:
        raise ValueError("explicit humor preference required")
    if person_state.get("role") != "person" or person_state.get("subject") != speaker:
        raise ValueError("emotion belongs to a different subject")
    if person_state.get("state") != "resolved":
        return {"intent": "unresolved", "humor": False, "owner": speaker}
    intent = person_state["intent"]
    if intent not in ("listen", "advice", "celebrate", "discuss", "unresolved"):
        raise ValueError("invalid intent")
    return {"intent": intent, "humor": humor_opt_in and not no_humor and intent == "celebrate", "owner": speaker}
