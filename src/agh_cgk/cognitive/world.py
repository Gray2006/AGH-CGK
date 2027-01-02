"""Scoped temporal evidence graph. Hypotheses and verified evidence are distinct."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path

from ..runtime.budget import LeaseConflict, _identifier, _integer


@dataclass(frozen=True)
class Fact:
    event_id: str
    scope: str
    subject: str
    relation: str
    context: str
    value: str
    source: str
    effective_ms: int
    recorded_ms: int
    kind: str = "observation"
    dependencies: tuple[str, ...] = ()
    replaces: str | None = None
    verifier: str | None = None
    receipt: str | None = None

    @property
    def slot(self):
        return self.subject, self.relation, self.context

    def __post_init__(self):
        for v in (self.event_id, self.scope, self.subject, self.relation, self.context, self.value, self.source):
            _identifier(v)
        _integer(self.effective_ms)
        _integer(self.recorded_ms)
        if self.kind not in ("observation", "hypothesis", "verified"):
            raise ValueError("invalid support kind")
        if (
            type(self.dependencies) is not tuple
            or len(self.dependencies) > 16
            or len(set(self.dependencies)) != len(self.dependencies)
        ):
            raise ValueError("bounded unique evidence dependencies required")
        for dep in self.dependencies:
            _identifier(dep)
        if self.event_id in self.dependencies or self.replaces == self.event_id:
            raise ValueError("self dependency")
        if self.replaces is not None:
            _identifier(self.replaces)
        if self.dependencies and self.kind == "observation":
            raise ValueError("derived conclusions require hypothesis or independent verification")
        if self.kind == "verified":
            _identifier(self.verifier)
            _identifier(self.receipt)
            if self.verifier == self.source:
                raise ValueError("independent verifier required")
        elif self.verifier is not None or self.receipt is not None:
            raise ValueError("receipt only for verified evidence")


class WorldLedger:
    """Host-owned, opt-in evidence dependencies and as-of reconciliation.

    'verified' means the host supplies an independent verification receipt; the
    ledger cannot prove observational truth. Hypotheses cannot self-promote.
    Revocation removes payloads and never restores an old source chain.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS world_facts(
                event_id TEXT PRIMARY KEY,scope TEXT NOT NULL,subject TEXT NOT NULL,relation TEXT NOT NULL,
                context TEXT NOT NULL,value TEXT NOT NULL,source TEXT NOT NULL,effective_ms INTEGER NOT NULL,
                recorded_ms INTEGER NOT NULL,kind TEXT NOT NULL,dependencies TEXT NOT NULL,
                replaces TEXT,verifier TEXT,receipt TEXT UNIQUE)""")
            db.execute("""CREATE INDEX IF NOT EXISTS world_scope_time
                ON world_facts(scope,effective_ms,recorded_ms)""")
            db.execute("""CREATE INDEX IF NOT EXISTS world_scope_slot_time
                ON world_facts(scope,subject,relation,context,effective_ms,recorded_ms)""")
            db.execute("""CREATE INDEX IF NOT EXISTS world_scope_known
                ON world_facts(scope,recorded_ms)""")
            db.execute("""CREATE TABLE IF NOT EXISTS world_revoked(
                scope TEXT,source TEXT,PRIMARY KEY(scope,source))""")
            db.execute("""CREATE TABLE IF NOT EXISTS world_revoked_events(
                event_id TEXT PRIMARY KEY, receipt TEXT UNIQUE)""")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _from(row):
        row = list(row)
        row[10] = tuple(json.loads(row[10]))
        return Fact(*row)

    def record(self, fact: Fact, *, authorized: bool):
        if authorized is not True or type(fact) is not Fact:
            raise PermissionError("host-authorized typed evidence required")
        payload = (
            fact.event_id,
            fact.scope,
            *fact.slot,
            fact.value,
            fact.source,
            fact.effective_ms,
            fact.recorded_ms,
            fact.kind,
            json.dumps(fact.dependencies, separators=(",", ":")),
            fact.replaces,
            fact.verifier,
            fact.receipt,
        )
        with self._db() as db:
            if db.execute(
                "SELECT 1 FROM world_revoked_events WHERE event_id=? OR receipt=?", (fact.event_id, fact.receipt)
            ).fetchone():
                raise LeaseConflict("withdrawn event or receipt cannot be reused")
            old = db.execute("SELECT * FROM world_facts WHERE event_id=?", (fact.event_id,)).fetchone()
            if old:
                if old != payload:
                    raise LeaseConflict("event identity changed")
                return False
            if db.execute(
                "SELECT 1 FROM world_revoked WHERE scope=? AND source=?", (fact.scope, fact.source)
            ).fetchone():
                raise LeaseConflict("source withdrawn")
            for dep in fact.dependencies:
                parent = db.execute("SELECT scope,recorded_ms FROM world_facts WHERE event_id=?", (dep,)).fetchone()
                if parent is None or parent[0] != fact.scope or parent[1] > fact.recorded_ms:
                    raise LeaseConflict("unknown, out-of-scope or future dependency")
            if fact.replaces is not None:
                prev = db.execute("SELECT * FROM world_facts WHERE event_id=?", (fact.replaces,)).fetchone()
                if not prev:
                    raise LeaseConflict("revision predecessor unavailable")
                p = self._from(prev)
                if (
                    (p.scope, p.source, p.slot) != (fact.scope, fact.source, fact.slot)
                    or p.effective_ms > fact.effective_ms
                    or p.recorded_ms > fact.recorded_ms
                    or (p.kind != "hypothesis" and fact.kind == "hypothesis")
                ):
                    raise LeaseConflict("revision must preserve source and scope")
            try:
                db.execute("INSERT INTO world_facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)", payload)
            except sqlite3.IntegrityError as exc:
                raise LeaseConflict("verification receipt conflict") from exc
            return True

    def withdraw(self, scope, source, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("host authorization required")
        _identifier(scope)
        _identifier(source)
        with self._db() as db:
            db.execute("INSERT OR IGNORE INTO world_revoked VALUES(?,?)", (scope, source))
            db.execute(
                """INSERT OR IGNORE INTO world_revoked_events
                SELECT event_id,receipt FROM world_facts WHERE scope=? AND source=?""",
                (scope, source),
            )
            # Preserve other source evidence, but remove this source's payload.
            return db.execute("DELETE FROM world_facts WHERE scope=? AND source=?", (scope, source)).rowcount

    def resolve(self, scope, subject, relation, context, *, effective_ms, known_ms):
        slot = (subject, relation, context)
        return self.resolve_many(scope, (slot,), effective_ms=effective_ms, known_ms=known_ms)[slot]

    def resolve_many(self, scope, slots, *, effective_ms, known_ms):
        """Resolve all requested slots against one immutable read snapshot."""
        with self._db() as db:
            raw, slots = self._snapshot_rows(db, scope, slots, effective_ms=effective_ms, known_ms=known_ms)
        return self._resolve_snapshot(raw, slots)

    def resolve_indexed_many(self, scope, slots, *, effective_ms, known_ms):
        """Opt-in complete relevant-slot closure, instead of loading the whole world.

        All revisions of every reachable slot are fetched within one snapshot.
        Missing dependency ids remain missing. Overflow always defers rather
        than returning incomplete evidence. The original resolver is retained.
        """
        with self._db() as db:
            raw, requested = self._indexed_snapshot_rows(db, scope, slots, effective_ms=effective_ms, known_ms=known_ms)
        return self._resolve_snapshot(raw, requested)

    @staticmethod
    def _indexed_snapshot_rows(db, scope, slots, *, effective_ms, known_ms):
        _identifier(scope)
        _integer(effective_ms)
        _integer(known_ms)
        requested = tuple(slots)
        if len(requested) > 64 or any(type(s) is not tuple or len(s) != 3 for s in requested):
            raise ValueError("bounded slot batch required")
        for slot in requested:
            for value in slot:
                _identifier(value)

        pending = set(requested)
        visited = set()
        dep_seen = set()
        gathered = {}
        while pending:
            if len(visited) + len(pending) > 4096:
                return None, requested
            batch = tuple(sorted(pending)[:64])
            pending.difference_update(batch)
            visited.update(batch)
            deps = set()
            for slot in batch:
                rows = tuple(
                    db.execute(
                        """SELECT * FROM world_facts WHERE scope=? AND subject=? AND relation=? AND context=?
                    AND effective_ms<=? AND recorded_ms<=? LIMIT ?""",
                        (scope, *slot, effective_ms, known_ms, 10001 - len(gathered)),
                    )
                )
                if len(gathered) + len(rows) > 10000:
                    return None, requested
                for row in rows:
                    gathered[row[0]] = row
                    deps.update(json.loads(row[10]))
            deps.difference_update(dep_seen)
            dep_seen.update(deps)
            if len(dep_seen) > 16384:
                return None, requested
            ids = tuple(sorted(deps))
            for start in range(0, len(ids), 128):
                part = ids[start : start + 128]
                marks = ",".join(["?"] * len(part))
                parents = db.execute(
                    f"""SELECT subject,relation,context FROM world_facts
                    WHERE scope=? AND event_id IN ({marks}) AND effective_ms<=? AND recorded_ms<=?""",
                    (scope, *part, effective_ms, known_ms),
                )
                pending.update(slot for slot in parents if slot not in visited)
        return tuple(gathered.values()), requested

    def _resolve_in_db(self, db, scope, slots, *, effective_ms, known_ms, indexed=False):
        """Use the caller's already-open shared local transaction."""
        if type(indexed) is not bool:
            raise ValueError("explicit indexed route flag required")
        read = self._indexed_snapshot_rows if indexed else self._snapshot_rows
        raw, slots = read(db, scope, slots, effective_ms=effective_ms, known_ms=known_ms)
        return self._resolve_snapshot(raw, slots)

    @staticmethod
    def _snapshot_rows(db, scope, slots, *, effective_ms, known_ms):
        _identifier(scope)
        slots = tuple(slots)
        if len(slots) > 64 or any(type(s) is not tuple or len(s) != 3 for s in slots):
            raise ValueError("bounded slot batch required")
        for slot in slots:
            for v in slot:
                _identifier(v)
        _integer(effective_ms)
        _integer(known_ms)
        raw = tuple(
            db.execute(
                """SELECT * FROM world_facts
                WHERE scope=? AND effective_ms<=? AND recorded_ms<=? LIMIT 10001""",
                (scope, effective_ms, known_ms),
            )
        )
        return raw, slots

    def _resolve_snapshot(self, raw, slots):
        # A bounded evaluation, no silent partial snapshot.
        if raw is None or len(raw) > 10000:
            return {slot: {"state": "deferred", "value": None, "evidence": (), "hypotheses": ()} for slot in slots}
        facts = {r[0]: self._from(r) for r in raw}
        replaced = {f.replaces for f in facts.values() if f.replaces is not None}
        heads = {}
        for f in facts.values():
            if f.event_id not in replaced:
                heads.setdefault(f.slot, []).append(f)
        visiting = set()
        memo = {}

        def assess(slot, depth=0):
            if slot in memo:
                return memo[slot]
            if slot in visiting or depth > 32:
                return ("deferred", None, ())
            visiting.add(slot)
            valid = []
            deferred = False
            try:
                for f in heads.get(slot, ()):
                    if f.kind == "hypothesis":
                        continue
                    ok = True
                    for dep in f.dependencies:
                        parent = facts.get(dep)
                        if not parent:
                            ok = False
                            break
                        state, _value, ids = assess(parent.slot, depth + 1)
                        deferred = deferred or state == "deferred"
                        if state != "resolved" or dep not in ids:
                            ok = False
                            break
                    if ok:
                        valid.append(f)
                values = {f.value for f in valid}
                if deferred:
                    result = ("deferred", None, ())
                elif len(values) == 1:
                    result = ("resolved", next(iter(values)), tuple(sorted(f.event_id for f in valid)))
                elif len(values) > 1:
                    result = ("conflict", None, ())
                else:
                    result = ("unknown", None, ())
                memo[slot] = result
                return result
            finally:
                visiting.remove(slot)

        answers = {}
        for slot in slots:
            state, value, ids = assess(slot)
            hypot = tuple(sorted(f.event_id for f in heads.get(slot, ()) if f.kind == "hypothesis"))
            if state == "unknown" and hypot:
                state = "unverified"
            answers[slot] = {"state": state, "value": value, "evidence": ids, "hypotheses": hypot}
        return answers

    def evidence_metadata(self, scope, ids, *, known_ms):
        """Host-only provenance query, no values or content."""
        with self._db() as db:
            return self._evidence_metadata_in_db(db, scope, ids, known_ms=known_ms)

    def _evidence_metadata_in_db(self, db, scope, ids, *, known_ms):
        _identifier(scope)
        _integer(known_ms)
        ids = tuple(ids)
        if len(ids) > 64 or len(set(ids)) != len(ids):
            raise ValueError("bounded unique evidence ids")
        for value in ids:
            _identifier(value)
        result = {}
        for value in ids:
            row = db.execute(
                """SELECT kind,source,effective_ms,recorded_ms FROM world_facts
                WHERE scope=? AND event_id=? AND recorded_ms<=?""",
                (scope, value, known_ms),
            ).fetchone()
            if row is not None:
                result[value] = {"kind": row[0], "source": row[1], "effective_ms": row[2], "recorded_ms": row[3]}
        return result
