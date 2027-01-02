"""Consent-scoped personal vocabulary. Context evidence, not a universal NLP oracle."""

import json
import sqlite3
import unicodedata
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..runtime.budget import LeaseConflict, _identifier, _integer


def _term(value):
    _identifier(value)
    # Do not remove punctuation: C++ and C, e.g., are distinct terms.
    return unicodedata.normalize("NFC", value).casefold()


def _tags(values):
    if type(values) is not tuple or len(values) > 16:
        raise ValueError("bounded tuple of context tags required")
    return tuple(sorted({_term(v) for v in values}))


@dataclass(frozen=True)
class Sense:
    event_id: str
    scope: str
    speaker: str
    term: str
    sense_id: str
    meaning: str
    contexts: tuple[str, ...]
    source: str
    effective_ms: int
    recorded_ms: int
    confirmed: bool
    origin: str = "user_confirmation"

    def __post_init__(self):
        for field in (self.event_id, self.scope, self.speaker, self.term, self.sense_id, self.meaning, self.source):
            _identifier(field)
        _tags(self.contexts)
        _integer(self.effective_ms)
        _integer(self.recorded_ms)
        if type(self.confirmed) is not bool:
            raise ValueError("confirmation flag must be explicit")
        if self.origin not in ("user_confirmation", "user_observation", "assistant_quote", "imported_example"):
            raise ValueError("invalid lexical provenance")
        if self.confirmed and self.origin != "user_confirmation":
            raise ValueError("only explicit personal confirmation can establish meaning")


@dataclass(frozen=True)
class LexicalAlias:
    """A host-confirmed alternate spelling/abbreviation for one exact sense."""

    event_id: str
    scope: str
    speaker: str
    alias: str
    target: str
    target_sense: str
    contexts: tuple[str, ...]
    source: str
    effective_ms: int
    recorded_ms: int

    def __post_init__(self):
        for v in (self.event_id, self.scope, self.speaker, self.alias, self.target, self.target_sense, self.source):
            _identifier(v)
        if _term(self.alias) == _term(self.target):
            raise ValueError("alias cannot point to itself")
        _tags(self.contexts)
        _integer(self.effective_ms)
        _integer(self.recorded_ms)


class ScopedLexicon:
    """One protected database per principal. Store only host-authorized examples.

    Explicit confirmation, not frequency or model inference, determines current
    meaning. Each source can revise its own sense; other sources are separate.
    An authorized withdrawal tombstone suppresses the entire old source chain.
    Caller must supply authenticated speaker and scope, plus both time bounds.
    """

    def __init__(self, path: Path, *, read_only: bool = False):
        self.path = Path(path)
        if type(read_only) is not bool:
            raise ValueError("explicit read-only mode required")
        self.read_only = read_only
        if read_only:
            if not self.path.is_absolute() or not self.path.is_file() or self.path.resolve(strict=True) != self.path:
                raise ValueError("existing absolute nonredirected database required")
            with self._db() as db:
                if not db.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='lexicon_senses'"
                ).fetchone():
                    raise ValueError("lexicon not initialized")
            return
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS lexicon_senses(
                event_id TEXT PRIMARY KEY,scope TEXT NOT NULL,speaker TEXT NOT NULL,
                term TEXT NOT NULL,sense_id TEXT NOT NULL,meaning TEXT NOT NULL,contexts TEXT NOT NULL,
                source TEXT NOT NULL,effective_ms INTEGER NOT NULL,recorded_ms INTEGER NOT NULL,
                confirmed INTEGER NOT NULL, origin TEXT NOT NULL DEFAULT 'user_confirmation',
                UNIQUE(scope,speaker,term,sense_id,source,effective_ms,confirmed))""")
            # Candidate schema migration: preserve explicit prior host-confirmed records.
            cols = {row[1] for row in db.execute("PRAGMA table_info(lexicon_senses)")}
            if "origin" not in cols:
                db.execute("ALTER TABLE lexicon_senses ADD COLUMN origin TEXT NOT NULL DEFAULT 'user_confirmation'")
            # Revoked chains remain fenced, even if an older event arrives later.
            db.execute("""CREATE TABLE IF NOT EXISTS lexicon_revoked(
                scope TEXT,speaker TEXT,source TEXT,PRIMARY KEY(scope,speaker,source))""")
            db.execute("""CREATE INDEX IF NOT EXISTS lexicon_lookup
                ON lexicon_senses(scope,speaker,term,effective_ms,recorded_ms)""")
            db.execute("""CREATE TABLE IF NOT EXISTS lexicon_aliases(
                event_id TEXT PRIMARY KEY,scope TEXT NOT NULL,speaker TEXT NOT NULL,
                alias TEXT NOT NULL,target TEXT NOT NULL,target_sense TEXT NOT NULL,
                contexts TEXT NOT NULL,source TEXT NOT NULL,effective_ms INTEGER NOT NULL,
                recorded_ms INTEGER NOT NULL,target_sources TEXT NOT NULL,
                UNIQUE(scope,speaker,alias,source,effective_ms))""")
            db.execute("""CREATE INDEX IF NOT EXISTS lexicon_alias_lookup
                ON lexicon_aliases(scope,speaker,alias,effective_ms,recorded_ms)""")

    @contextmanager
    def _db(self):
        if self.read_only:
            with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=15)) as db, db:
                db.execute("PRAGMA query_only=ON")
                db.execute("BEGIN")
                yield db
            return
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def record(self, event: Sense, *, consent: bool):
        if self.read_only or type(event) is not Sense or consent is not True:
            raise PermissionError("explicit learning consent required")
        values = (
            event.event_id,
            event.scope,
            event.speaker,
            _term(event.term),
            event.sense_id,
            event.meaning,
            json.dumps(_tags(event.contexts), ensure_ascii=False, separators=(",", ":")),
            event.source,
            event.effective_ms,
            event.recorded_ms,
            int(event.confirmed),
            event.origin,
        )
        with self._db() as db:
            if db.execute(
                "SELECT 1 FROM lexicon_revoked WHERE scope=? AND speaker=? AND source=?",
                (event.scope, event.speaker, event.source),
            ).fetchone():
                raise LeaseConflict("withdrawn source must not be reactivated")
            current = db.execute("SELECT * FROM lexicon_senses WHERE event_id=?", (event.event_id,)).fetchone()
            if current is not None:
                if current != values:
                    raise LeaseConflict("lexicon event changed")
                return False
            try:
                db.execute("INSERT INTO lexicon_senses VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", values)
            except sqlite3.IntegrityError as exc:
                raise LeaseConflict("conflicting revision") from exc
            return True

    def withdraw(self, scope, speaker, source, *, consent: bool):
        if self.read_only or consent is not True:
            raise PermissionError("explicit authorization required")
        for value in (scope, speaker, source):
            _identifier(value)
        with self._db() as db:
            db.execute("INSERT OR IGNORE INTO lexicon_revoked VALUES(?,?,?)", (scope, speaker, source))
            removed = db.execute(
                "DELETE FROM lexicon_senses WHERE scope=? AND speaker=? AND source=?", (scope, speaker, source)
            ).rowcount
            removed += db.execute(
                "DELETE FROM lexicon_aliases WHERE scope=? AND speaker=? AND source=?", (scope, speaker, source)
            ).rowcount
            from .model_definition import revoke_in_db

            return removed + revoke_in_db(db, scope, speaker, source)

    def propose(
        self,
        scope,
        speaker,
        term,
        contexts,
        *,
        effective_ms,
        known_ms,
        minimum_sources=3,
        minimum_span_ms=86400000,
        authorized: bool,
    ):
        """A repeated-use suggestion, never a confirmed personal meaning."""
        if authorized is not True:
            raise PermissionError("explicit private candidate retrieval required")
        for value in (scope, speaker):
            _identifier(value)
        _integer(effective_ms)
        _integer(known_ms)
        _integer(minimum_sources)
        _integer(minimum_span_ms)
        if not 2 <= minimum_sources <= 64:
            raise ValueError("at least two distinct observations required")
        ctx = set(_tags(contexts))
        with self._db() as db:
            rows = tuple(
                db.execute(
                    """SELECT sense_id,meaning,contexts,source,effective_ms,recorded_ms,confirmed,origin
                FROM lexicon_senses WHERE scope=? AND speaker=? AND term=? AND effective_ms<=? AND recorded_ms<=?
                ORDER BY effective_ms DESC,recorded_ms DESC,event_id LIMIT 2049""",
                    (scope, speaker, _term(term), effective_ms, known_ms),
                )
            )
        base = {
            "state": "insufficient",
            "meaning": None,
            "sources": (),
            "span_ms": 0,
            "requires_confirmation": True,
            "confirmed": False,
            "model_calls": 0,
        }
        if len(rows) > 2048:
            return {**base, "state": "deferred"}
        latest = {}
        for sense, meaning, raw, source, effective, _recorded, confirmed, origin in rows:
            if confirmed or origin == "user_observation":
                latest.setdefault((source, sense, confirmed), (meaning, frozenset(json.loads(raw)), effective))
        observed = {}
        for (source, _sense, confirmed), (meaning, tags, when) in latest.items():
            if not tags <= ctx:
                continue
            if confirmed:
                # An already established sense must be revised explicitly,
                # not silently superseded by repeated unconfirmed guesses.
                return {**base, "state": "already_confirmed"}
            observed.setdefault(meaning, {}).setdefault(source, []).append(when)
        if len(observed) > 1:
            return {**base, "state": "conflict"}
        if not observed:
            return base
        meaning, sources = next(iter(observed.items()))
        all_times = [t for times in sources.values() for t in times]
        span = max(all_times) - min(all_times)
        if len(sources) < minimum_sources or span < minimum_span_ms:
            return base
        return {**base, "state": "candidate", "meaning": meaning, "sources": tuple(sorted(sources)), "span_ms": span}

    def resolve(self, scope, speaker, term, contexts, *, effective_ms, known_ms):
        for value in (scope, speaker):
            _identifier(value)
        _integer(effective_ms)
        _integer(known_ms)
        ctx = set(_tags(contexts))
        with self._db() as db:
            rows = self._sense_rows(db, scope, speaker, term, effective_ms, known_ms)
        return self._resolve_rows(rows, ctx)

    @staticmethod
    def _sense_rows(db, scope, speaker, term, effective_ms, known_ms, *, sense=None, bounded=False):
        sql = """SELECT sense_id,meaning,contexts,source,effective_ms,recorded_ms,confirmed
                FROM lexicon_senses WHERE scope=? AND speaker=? AND term=? AND effective_ms<=? AND recorded_ms<=?"""
        args = (scope, speaker, _term(term), effective_ms, known_ms)
        if sense is not None:
            _identifier(sense)
            sql += " AND sense_id=?"
            args += (sense,)
        sql += " ORDER BY effective_ms DESC,recorded_ms DESC,event_id"
        if bounded:
            sql += " LIMIT 2049"
        return tuple(db.execute(sql, args))

    @staticmethod
    def _resolve_rows(rows, ctx):
        latest = {}
        observed_count = 0
        for sense, meaning, raw, source, _effective, _recorded, confirmed in rows:
            if not confirmed:
                observed_count += 1
                continue
            latest.setdefault((sense, source), (meaning, frozenset(json.loads(raw))))
        matches = []
        for (sense, source), (meaning, tags) in latest.items():
            if tags <= ctx:
                matches.append((len(tags), sense, meaning, source))
        if not matches:
            return {
                "state": "ambiguous" if latest else "unknown",
                "meaning": None,
                "candidate_observations": observed_count,
            }
        specificity = max(row[0] for row in matches)
        best = [row for row in matches if row[0] == specificity]
        meanings = {row[2] for row in best}
        if len(meanings) != 1:
            return {"state": "ambiguous", "meaning": None, "candidate_observations": observed_count}
        return {
            "state": "resolved",
            "meaning": next(iter(meanings)),
            "sources": tuple(sorted({row[3] for row in best})),
            "candidate_observations": observed_count,
        }

    def record_alias(self, event: LexicalAlias, *, consent: bool):
        if self.read_only or consent is not True or type(event) is not LexicalAlias:
            raise PermissionError("explicit direct confirmation required")
        row = (
            event.event_id,
            event.scope,
            event.speaker,
            _term(event.alias),
            _term(event.target),
            event.target_sense,
            json.dumps(_tags(event.contexts), ensure_ascii=False, separators=(",", ":")),
            event.source,
            event.effective_ms,
            event.recorded_ms,
        )
        with self._db() as db:
            if db.execute(
                "SELECT 1 FROM lexicon_revoked WHERE scope=? AND speaker=? AND source=?",
                (event.scope, event.speaker, event.source),
            ).fetchone():
                raise LeaseConflict("withdrawn alias source")
            old = db.execute("SELECT * FROM lexicon_aliases WHERE event_id=?", (event.event_id,)).fetchone()
            if old is not None:
                if old[:-1] != row:
                    raise LeaseConflict("alias identity conflict")
                return False
            target = self._sense_rows(
                db,
                event.scope,
                event.speaker,
                event.target,
                event.effective_ms,
                event.recorded_ms,
                sense=event.target_sense,
                bounded=True,
            )
            if len(target) > 2048:
                raise LeaseConflict("alias target must be bounded")
            resolved = self._resolve_rows(target, set(_tags(event.contexts)))
            if resolved["state"] != "resolved":
                raise LeaseConflict("alias target must be a currently confirmed direct sense")
            # Bind the original confirmed source chain, not an identifier that
            # might later be recreated after consent is withdrawn.
            chains = json.dumps(resolved["sources"], ensure_ascii=False, separators=(",", ":"))
            try:
                db.execute("INSERT INTO lexicon_aliases VALUES(?,?,?,?,?,?,?,?,?,?,?)", (*row, chains))
            except sqlite3.IntegrityError as exc:
                raise LeaseConflict("conflicting alias revision") from exc
            return True

    def resolve_with_aliases(self, scope, speaker, term, contexts, *, effective_ms, known_ms):
        """Optional exact alias path. No inferred synonym or alias chaining."""
        for v in (scope, speaker):
            _identifier(v)
        _integer(effective_ms)
        _integer(known_ms)
        ctx = set(_tags(contexts))
        base = {"state": "unknown", "meaning": None, "candidate_observations": 0}
        with self._db() as db:
            direct = self._sense_rows(db, scope, speaker, term, effective_ms, known_ms, bounded=True)
            if len(direct) > 2048:
                return {**base, "state": "deferred"}
            current = self._resolve_rows(direct, ctx)
            # Existing personal meanings, including ambiguous senses, take
            # precedence over the optional alias path.
            if current["state"] != "unknown":
                return current
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lexicon_aliases'").fetchone():
                return current
            rows = tuple(
                db.execute(
                    """SELECT target,target_sense,contexts,source,target_sources FROM lexicon_aliases
                WHERE scope=? AND speaker=? AND alias=? AND effective_ms<=? AND recorded_ms<=?
                ORDER BY effective_ms DESC,recorded_ms DESC,event_id LIMIT 2049""",
                    (scope, speaker, _term(term), effective_ms, known_ms),
                )
            )
            if len(rows) > 2048:
                return {**base, "state": "deferred"}
            latest = {}
            for target, sense, raw, source, chains in rows:
                latest.setdefault(source, (target, sense, set(json.loads(raw)), set(json.loads(chains))))
            matches = [
                (len(tags), target, sense, source, chains)
                for source, (target, sense, tags, chains) in latest.items()
                if tags <= ctx
            ]
            if not matches:
                return {**current, "state": "ambiguous" if latest else "unknown"}
            specificity = max(x[0] for x in matches)
            best = [x for x in matches if x[0] == specificity]
            targets = {(x[1], x[2]) for x in best}
            if len(targets) != 1:
                return {**current, "state": "ambiguous"}
            term_target, sense = next(iter(targets))
            target = self._sense_rows(
                db, scope, speaker, term_target, effective_ms, known_ms, sense=sense, bounded=True
            )
            if len(target) > 2048:
                return {**base, "state": "deferred"}
            resolved = self._resolve_rows(target, ctx)
            if resolved["state"] != "resolved":
                return {**current, "state": resolved["state"]}
            if any(not (set(resolved["sources"]) & x[4]) for x in best):
                return {**current, "state": "unknown"}
            return {
                **resolved,
                "sources": tuple(sorted(set(resolved["sources"]) | {x[3] for x in best})),
                "alias_target": term_target,
                "alias_sense": sense,
            }
