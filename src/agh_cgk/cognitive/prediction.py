"""Durable predictions evaluated against later observed world evidence."""

import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from ..runtime.budget import LeaseConflict, _identifier, _integer
from .world import WorldLedger


@dataclass(frozen=True)
class Forecast:
    case_id: str
    scope: str
    subject: str
    relation: str
    context: str
    expected: str
    made_ms: int
    due_ms: int
    method_version: str

    def __post_init__(self):
        for v in (
            self.case_id,
            self.scope,
            self.subject,
            self.relation,
            self.context,
            self.expected,
            self.method_version,
        ):
            _identifier(v)
        _integer(self.made_ms)
        _integer(self.due_ms)
        if self.due_ms <= self.made_ms:
            raise ValueError("prediction must precede observation horizon")


class PredictionArchive:
    """No causal generalization: exact conditional prediction + error receipt."""

    def __init__(self, path: Path, world: WorldLedger):
        self.path = Path(path)
        if not isinstance(world, WorldLedger) or world.path.resolve() != self.path.resolve():
            raise ValueError("prediction and evidence must share one protected database")
        self.world = world
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_predictions(
                case_id TEXT PRIMARY KEY,scope TEXT NOT NULL,spec TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_prediction_outcomes(
                receipt TEXT PRIMARY KEY,case_id TEXT NOT NULL,known_ms INTEGER NOT NULL,
                outcome TEXT NOT NULL,evidence TEXT NOT NULL,UNIQUE(case_id,known_ms))""")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def register(self, f: Forecast, *, authorized: bool):
        if authorized is not True or type(f) is not Forecast:
            raise PermissionError("host-authorized prediction required")
        body = json.dumps(asdict(f), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        with self._db() as db:
            old = db.execute("SELECT scope,spec FROM cognitive_predictions WHERE case_id=?", (f.case_id,)).fetchone()
            if old:
                if old != (f.scope, body):
                    raise LeaseConflict("prediction identity changed")
                return False
            known = self.world._resolve_in_db(
                db, f.scope, ((f.subject, f.relation, f.context),), effective_ms=f.due_ms, known_ms=f.made_ms
            )[(f.subject, f.relation, f.context)]
            if known["state"] == "resolved":
                raise LeaseConflict("target already resolved before prediction")
            db.execute("INSERT INTO cognitive_predictions VALUES(?,?,?)", (f.case_id, f.scope, body))
            return True

    @staticmethod
    def _load_in_db(db, scope, case_id):
        for v in (scope, case_id):
            _identifier(v)
        row = db.execute("SELECT scope,spec FROM cognitive_predictions WHERE case_id=?", (case_id,)).fetchone()
        if not row or row[0] != scope:
            raise LeaseConflict("prediction identity or scope mismatch")
        return Forecast(**json.loads(row[1]))

    def _observed_in_db(self, db, f, known_ms):
        _integer(known_ms)
        if known_ms < f.due_ms:
            raise LeaseConflict("prediction horizon not reached")
        slot = (f.subject, f.relation, f.context)
        result = self.world._resolve_in_db(db, f.scope, (slot,), effective_ms=f.due_ms, known_ms=known_ms)[slot]
        if result["state"] != "resolved":
            return ("unknown", ())
        ids = result["evidence"]
        meta = self.world._evidence_metadata_in_db(db, f.scope, ids, known_ms=known_ms)
        if set(meta) != set(ids) or not any(
            r["kind"] == "observation" and r["recorded_ms"] > f.made_ms and r["effective_ms"] >= f.made_ms
            for r in meta.values()
        ):
            return ("unknown", ())
        # Do not score on a derived hypothesis alone or an old observation.
        return ("matched" if result["value"] == f.expected else "missed", tuple(sorted(ids)))

    def evaluate(self, scope, case_id, *, known_ms, receipt, independently_verified: bool, authorized: bool):
        if independently_verified is not True or authorized is not True:
            raise PermissionError("verified observed outcome required")
        _identifier(receipt)
        with self._db() as db:
            f = self._load_in_db(db, scope, case_id)
            state, ids = self._observed_in_db(db, f, known_ms)
            payload = (receipt, case_id, known_ms, state, json.dumps(ids, separators=(",", ":")))
            old = db.execute("SELECT * FROM cognitive_prediction_outcomes WHERE receipt=?", (receipt,)).fetchone()
            if old:
                if old != payload:
                    raise LeaseConflict("prediction receipt changed")
            else:
                try:
                    db.execute("INSERT INTO cognitive_prediction_outcomes VALUES(?,?,?,?,?)", payload)
                except sqlite3.IntegrityError as exc:
                    raise LeaseConflict("duplicate evaluation horizon") from exc
        return {"outcome": state, "evidence": ids, "policy_changed": False}

    def review(self, scope, case_id, *, receipt, known_ms):
        _identifier(receipt)
        with self._db() as db:
            f = self._load_in_db(db, scope, case_id)
            row = db.execute(
                "SELECT case_id,known_ms,outcome,evidence FROM cognitive_prediction_outcomes WHERE receipt=?",
                (receipt,),
            ).fetchone()
            _integer(known_ms)
            if not row or row[0] != case_id or known_ms < row[1]:
                raise LeaseConflict("unknown or future evaluation receipt")
            current, ids = self._observed_in_db(db, f, known_ms)
            return {
                "recorded_outcome": row[2],
                "current_outcome": current,
                "stale": (current, ids) != (row[2], tuple(json.loads(row[3]))),
                "policy_changed": False,
            }
