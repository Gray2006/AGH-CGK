"""Scope-bound capability receipts and prediction evaluation.

A measured capability map is not consciousness or proof of generalization.
A host records independently checked outcomes. No autonomous policy promotion.
"""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from ..runtime.budget import LeaseConflict, _identifier, _integer


@dataclass(frozen=True)
class Trial:
    receipt: str
    scope: str
    family: str
    strategy: str
    version: str
    sample: str
    held_out: bool
    outcome: str
    tokens: int | None
    latency_ms: int

    def __post_init__(self):
        for v in (self.receipt, self.scope, self.family, self.strategy, self.version, self.sample):
            _identifier(v)
        if type(self.held_out) is not bool or self.outcome not in ("pass", "fail", "unknown"):
            raise ValueError("invalid measured trial")
        if self.tokens is not None:
            _integer(self.tokens)
        _integer(self.latency_ms)


class ExperienceArchive:
    """Store one independently checked sample per exact strategy version."""

    def __init__(self, path: Path):
        self.path = Path(path)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS experience_trials(
                receipt TEXT PRIMARY KEY,scope TEXT,family TEXT,strategy TEXT,version TEXT,sample TEXT,
                held_out INTEGER,outcome TEXT,tokens INTEGER,latency_ms INTEGER,
                UNIQUE(scope,family,strategy,version,sample))""")
            db.execute("""CREATE INDEX IF NOT EXISTS experience_lookup
                ON experience_trials(scope,family,strategy,version,held_out)""")
            db.execute("CREATE TABLE IF NOT EXISTS experience_trial_stale(receipt TEXT PRIMARY KEY)")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def record(self, t: Trial, *, independently_verified: bool, authorized: bool):
        if independently_verified is not True or authorized is not True or type(t) is not Trial:
            raise PermissionError("host-verified trial required")
        with self._db() as db:
            return self._record_in_db(db, t)

    @staticmethod
    def _record_in_db(db, t):
        row = (
            t.receipt,
            t.scope,
            t.family,
            t.strategy,
            t.version,
            t.sample,
            int(t.held_out),
            t.outcome,
            t.tokens,
            t.latency_ms,
        )
        old = db.execute("SELECT * FROM experience_trials WHERE receipt=?", (t.receipt,)).fetchone()
        if old:
            if old != row:
                raise LeaseConflict("trial receipt changed")
            return False
        try:
            db.execute("INSERT INTO experience_trials VALUES(?,?,?,?,?,?,?,?,?,?)", row)
        except sqlite3.IntegrityError as exc:
            raise LeaseConflict("sample already measured for this version") from exc
        return True

    def capability(self, scope, family, strategy, version, *, minimum_samples=20, target_bps=8000):
        for v in (scope, family, strategy, version):
            _identifier(v)
        _integer(minimum_samples, positive=True)
        _integer(target_bps)
        if target_bps > 10000:
            raise ValueError("invalid quality threshold")
        with self._db() as db:
            rows = tuple(
                db.execute(
                    """SELECT CASE WHEN s.receipt IS NULL THEN t.outcome ELSE 'unknown' END,
                    t.tokens,t.latency_ms FROM experience_trials t
                    LEFT JOIN experience_trial_stale s ON t.receipt=s.receipt
                WHERE t.scope=? AND t.family=? AND t.strategy=? AND t.version=? AND t.held_out=1""",
                    (scope, family, strategy, version),
                )
            )
        n = len(rows)
        passed = sum(r[0] == "pass" for r in rows)
        unknown = sum(r[0] == "unknown" for r in rows)
        known_tokens = [r[1] for r in rows if r[1] is not None]
        state = (
            "insufficient"
            if n < minimum_samples or unknown
            else "gap"
            if passed * 10000 < target_bps * n
            else "measured"
        )
        return {
            "state": state,
            "samples": n,
            "passed": passed,
            "unknown": unknown,
            "pass_rate": str(Fraction(passed, n)) if n else None,
            "tokens": sum(known_tokens) if len(known_tokens) == n else None,
            "unknown_usage": n - len(known_tokens),
            "policy_changed": False,
        }
