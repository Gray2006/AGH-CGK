"""Durable opt-in training receipts; no automatic strategy activation."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict
from itertools import islice
from pathlib import Path

from ..runtime.budget import LeaseConflict, _identifier
from .learning import Case, CheckedCase, MethodOutcome, induce

_MAX_CASES = 4096
_MAX_PAYLOAD = 65536
_MAX_ARCHIVE_BYTES = 16 * 1024 * 1024


def _hash(text: str):
    return hashlib.sha256(text.encode()).hexdigest()


def _keys(row):
    return tuple(_hash(value) for value in (row.case.case_id, row.receipt, row.case.input_digest))


def _encode(row):
    if type(row) is not CheckedCase or row.split != "train":
        raise ValueError("only independently checked training receipts may be retained")
    data = json.dumps(asdict(row), ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    if len(data.encode()) > _MAX_PAYLOAD:
        raise ValueError("training receipt exceeds bound")
    return data


def _decode(data):
    if len(data.encode()) > _MAX_PAYLOAD:
        raise LeaseConflict("training receipt exceeds bound")
    payload = json.loads(data)
    fields = payload["case"]
    fields["attributes"] = tuple(tuple(x) for x in fields["attributes"])
    case = Case(**fields)
    row = CheckedCase(
        case,
        payload["receipt"],
        payload["split"],
        tuple(MethodOutcome(**x) for x in payload["outcomes"]),
    )
    if _encode(row) != data:
        raise LeaseConflict("training receipt schema or canonical form changed")
    return row


class TrainingArchive:
    """One host-bound principal/scope, durable exact receipt replay and revocation.

    The host, not a model, is responsible for independent measurement and
    authorization. This archive retains evidence for a new candidate rule;
    it cannot mark that rule verified, activate it, or execute a method.
    """

    def __init__(self, path: Path, principal: str, scope: str):
        _identifier(principal)
        _identifier(scope)
        self.path = Path(path)
        self.identity = (principal, scope)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_training(
                principal TEXT NOT NULL, scope TEXT NOT NULL, case_key TEXT NOT NULL,
                receipt_key TEXT NOT NULL, input_key TEXT NOT NULL,
                payload TEXT NOT NULL, digest TEXT NOT NULL,
                PRIMARY KEY(principal,scope,case_key),
                UNIQUE(principal,scope,receipt_key), UNIQUE(principal,scope,input_key))""")
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_training_revoked(
                principal TEXT NOT NULL, scope TEXT NOT NULL, key_type INTEGER NOT NULL,
                key_hash TEXT NOT NULL, PRIMARY KEY(principal,scope,key_type,key_hash))""")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            # Refuse unbound DBs and another authenticated identity.
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='cognitive_host_identity'"
            ).fetchone():
                raise PermissionError("training archive must be bound to host identity")
            row = db.execute("SELECT principal,scope FROM cognitive_host_identity WHERE id=1").fetchone()
            if row != self.identity:
                raise PermissionError("training archive identity mismatch")
            yield db

    def record(self, rows, *, independently_verified: bool, authorized: bool):
        if independently_verified is not True or authorized is not True:
            raise PermissionError("explicit verified training permission required")
        values = tuple(islice(iter(rows), _MAX_CASES + 1))
        if not 1 <= len(values) <= _MAX_CASES:
            raise ValueError("bounded training batch required")
        payloads = tuple(_encode(row) for row in values)
        keys = tuple(_keys(row) for row in values)
        if any(len({v[i] for v in keys}) != len(keys) for i in range(3)):
            raise ValueError("training batch duplicates")
        added = 0
        with self._db() as db:
            count, storage_bytes = db.execute(
                "SELECT COUNT(*),COALESCE(SUM(length(CAST(payload AS BLOB))),0) "
                "FROM cognitive_training WHERE principal=? AND scope=?",
                self.identity,
            ).fetchone()
            for (ck, rk, ik), data in zip(keys, payloads, strict=True):
                if db.execute(
                    """SELECT 1 FROM cognitive_training_revoked WHERE principal=? AND scope=? AND
                    ((key_type=0 AND key_hash=?) OR (key_type=1 AND key_hash=?) OR (key_type=2 AND key_hash=?))""",
                    (*self.identity, ck, rk, ik),
                ).fetchone():
                    raise LeaseConflict("withdrawn training evidence cannot be retained again")
                existing = db.execute(
                    """SELECT case_key,receipt_key,input_key,payload,digest FROM cognitive_training
                    WHERE principal=? AND scope=? AND (case_key=? OR receipt_key=? OR input_key=?)""",
                    (*self.identity, ck, rk, ik),
                ).fetchall()
                record = (ck, rk, ik, data, _hash(data))
                if existing:
                    if existing != [record]:
                        raise LeaseConflict("conflicting training identity or receipt")
                    continue
                if count + added >= _MAX_CASES or storage_bytes + len(data.encode()) > _MAX_ARCHIVE_BYTES:
                    raise ValueError("training epoch full")
                storage_bytes += len(data.encode())
                db.execute("INSERT INTO cognitive_training VALUES(?,?,?,?,?,?,?)", (*self.identity, *record))
                added += 1
        return added

    def records(self, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit training retrieval permission required")
        with self._db() as db:
            storage_bytes = db.execute(
                "SELECT COALESCE(SUM(length(CAST(payload AS BLOB))),0) "
                "FROM cognitive_training WHERE principal=? AND scope=?",
                self.identity,
            ).fetchone()[0]
            if storage_bytes > _MAX_ARCHIVE_BYTES:
                raise LeaseConflict("training archive exceeds byte bound")
            rows = db.execute(
                """SELECT case_key,receipt_key,input_key,payload,digest FROM cognitive_training
                WHERE principal=? AND scope=? ORDER BY case_key LIMIT ?""",
                (*self.identity, _MAX_CASES + 1),
            ).fetchall()
            if len(rows) > _MAX_CASES:
                raise LeaseConflict("training epoch exceeds bound")
        result = []
        for ck, rk, ik, payload, sha in rows:
            if _hash(payload) != sha:
                raise LeaseConflict("training receipt digest mismatch")
            try:
                row = _decode(payload)
            except (KeyError, TypeError, ValueError) as exc:
                raise LeaseConflict("training receipt malformed") from exc
            if _keys(row) != (ck, rk, ik):
                raise LeaseConflict("training receipt identity mismatch")
            result.append(row)
        return tuple(result)

    def fit(
        self,
        *,
        allowed_attributes,
        guard_attributes=(),
        minimum_support=4,
        minimum_domains=2,
        max_conditions=1,
        authorized: bool,
    ):
        # Every retained row was independently approved at ingestion; the host
        # separately authorizes fitting a candidate, never its activation.
        return induce(
            self.records(authorized=authorized),
            allowed_attributes=allowed_attributes,
            guard_attributes=guard_attributes,
            minimum_support=minimum_support,
            minimum_domains=minimum_domains,
            max_conditions=max_conditions,
            independently_verified=True,
            authorized=authorized,
        )

    def withdraw(self, receipt, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit withdrawal authorization required")
        _identifier(receipt)
        rk = _hash(receipt)
        with self._db() as db:
            row = db.execute(
                """SELECT case_key,receipt_key,input_key FROM cognitive_training
                WHERE principal=? AND scope=? AND receipt_key=?""",
                (*self.identity, rk),
            ).fetchone()
            if row is None:
                # Fence future arrival of the requested receipt too.
                db.execute("INSERT OR IGNORE INTO cognitive_training_revoked VALUES(?,?,1,?)", (*self.identity, rk))
                return False
            db.executemany(
                "INSERT OR IGNORE INTO cognitive_training_revoked VALUES(?,?,?,?)",
                ((*self.identity, i, key) for i, key in enumerate(row)),
            )
            db.execute(
                "DELETE FROM cognitive_training WHERE principal=? AND scope=? AND receipt_key=?", (*self.identity, rk)
            )
            return True
