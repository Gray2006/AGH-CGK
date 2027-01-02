"""Quarantined lexical research proposals grounded in host-owned source spans.

Citation integrity is not semantic verification. Model suggestions are never
stored as a user's statement or made visible to normal word recall.
"""

import hashlib
import json
import sqlite3
from dataclasses import dataclass

from ..runtime.budget import LeaseConflict, _identifier, _integer
from .lexicon import ScopedLexicon, _tags, _term


def _digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class DirectExample:
    source: str
    scope: str
    speaker: str
    text: str
    contexts: tuple[str, ...]
    effective_ms: int
    recorded_ms: int
    source_kind: str

    def __post_init__(self):
        for v in (self.source, self.scope, self.speaker):
            _identifier(v)
        if type(self.text) is not str or not 1 <= len(self.text) <= 2000:
            raise ValueError("bounded example required")
        _tags(self.contexts)
        _integer(self.effective_ms)
        _integer(self.recorded_ms)
        if self.source_kind != "direct-user":
            raise ValueError("host-authenticated direct user example required")


@dataclass(frozen=True)
class Citation:
    source: str
    quote: str

    def __post_init__(self):
        _identifier(self.source)
        _identifier(self.quote)


@dataclass(frozen=True)
class ModelMeaning:
    proposal_id: str
    scope: str
    speaker: str
    term: str
    contexts: tuple[str, ...]
    proposed_meaning: str
    model_receipt: str
    citations: tuple[Citation, ...]

    def __post_init__(self):
        for v in (self.proposal_id, self.scope, self.speaker, self.term, self.proposed_meaning, self.model_receipt):
            _identifier(v)
        _tags(self.contexts)
        if (
            type(self.citations) is not tuple
            or not 3 <= len(self.citations) <= 16
            or any(type(c) is not Citation for c in self.citations)
            or len({c.source for c in self.citations}) != len(self.citations)
        ):
            raise ValueError("distinct bounded citation set required")


class ModelDefinitionArchive:
    def __init__(self, lexicon: ScopedLexicon):
        self.lex = lexicon

    @staticmethod
    def _schema(db):
        db.execute("""CREATE TABLE IF NOT EXISTS lexical_model_proposals(
            proposal_id TEXT PRIMARY KEY,scope TEXT NOT NULL,speaker TEXT NOT NULL,
            receipt TEXT NOT NULL UNIQUE,term TEXT,contexts TEXT,meaning TEXT,
            proof_digest TEXT NOT NULL,state TEXT NOT NULL,
            review_receipt TEXT UNIQUE)""")
        db.execute("""CREATE TABLE IF NOT EXISTS lexical_model_sources(
            proposal_id TEXT NOT NULL,source TEXT NOT NULL,source_digest TEXT NOT NULL,
            PRIMARY KEY(proposal_id,source))""")
        db.execute("""CREATE INDEX IF NOT EXISTS lexical_model_source
            ON lexical_model_sources(source,proposal_id)""")

    def propose(self, proposal: ModelMeaning, examples, *, effective_ms, known_ms, authorized: bool):
        if authorized is not True or self.lex.read_only or type(proposal) is not ModelMeaning:
            raise PermissionError("explicit model-research retention authorization required")
        _integer(effective_ms)
        _integer(known_ms)
        examples = tuple(examples)
        if not 3 <= len(examples) <= 64 or any(type(x) is not DirectExample for x in examples):
            raise ValueError("bounded host direct example set required")
        by = {x.source: x for x in examples}
        if len(by) != len(examples):
            raise ValueError("source identities must be distinct")
        ctx = set(_tags(proposal.contexts))
        proof = []
        for cite in proposal.citations:
            x = by.get(cite.source)
            if (
                x is None
                or (x.scope, x.speaker) != (proposal.scope, proposal.speaker)
                or x.effective_ms > effective_ms
                or x.recorded_ms > known_ms
                or not ctx <= set(_tags(x.contexts))
                or x.text.count(cite.quote) != 1
                or _term(proposal.term) not in _term(cite.quote)
            ):
                raise LeaseConflict("citation does not bind a unique current direct source span")
            start = x.text.index(cite.quote)
            # Store only digests and source IDs, never verbatim example/quote.
            digest = _digest([x.scope, x.speaker, x.source, x.text, _tags(x.contexts), x.effective_ms, x.recorded_ms])
            proof.append((x.source, digest, start, start + len(cite.quote)))
        proof.sort()
        receipt_digest = _digest(proof)
        row = (
            proposal.proposal_id,
            proposal.scope,
            proposal.speaker,
            proposal.model_receipt,
            _term(proposal.term),
            json.dumps(_tags(proposal.contexts), ensure_ascii=False, separators=(",", ":")),
            proposal.proposed_meaning,
            receipt_digest,
            "pending",
            None,
        )
        with self.lex._db() as db:
            self._schema(db)
            for source, *_ in proof:
                if db.execute(
                    "SELECT 1 FROM lexicon_revoked WHERE scope=? AND speaker=? AND source=?",
                    (proposal.scope, proposal.speaker, source),
                ).fetchone():
                    raise LeaseConflict("withdrawn proposal source")
            old = db.execute(
                "SELECT * FROM lexical_model_proposals WHERE proposal_id=?", (proposal.proposal_id,)
            ).fetchone()
            if old is not None:
                if old[:8] != row[:8] or old[8] == "revoked":
                    raise LeaseConflict("model proposal identity conflict")
                return False
            if db.execute(
                "SELECT 1 FROM lexical_model_proposals WHERE review_receipt=?", (proposal.model_receipt,)
            ).fetchone():
                raise LeaseConflict("generator receipt already used for review")
            # Bound the entire optional research archive per principal.
            count = db.execute(
                "SELECT count(*) FROM lexical_model_proposals WHERE scope=? AND speaker=?",
                (proposal.scope, proposal.speaker),
            ).fetchone()[0]
            if count >= 2048:
                raise LeaseConflict("bounded model proposal archive full")
            try:
                db.execute("INSERT INTO lexical_model_proposals VALUES(?,?,?,?,?,?,?,?,?,?)", row)
                db.executemany(
                    "INSERT INTO lexical_model_sources VALUES(?,?,?)",
                    ((proposal.proposal_id, x[0], x[1]) for x in proof),
                )
            except sqlite3.IntegrityError as exc:
                raise LeaseConflict("duplicate proposal receipt") from exc
            return True

    def get(self, scope, speaker, proposal_id, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit private review authorization required")
        for v in (scope, speaker, proposal_id):
            _identifier(v)
        with self.lex._db() as db:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='lexical_model_proposals'"
            ).fetchone():
                return None
            row = db.execute(
                """SELECT term,contexts,meaning,proof_digest,state,review_receipt
                           FROM lexical_model_proposals WHERE scope=? AND speaker=? AND proposal_id=?""",
                (scope, speaker, proposal_id),
            ).fetchone()
        if row is None:
            return None
        return {
            "state": row[4],
            "term": row[0],
            "contexts": tuple(json.loads(row[1])) if row[1] else (),
            "meaning": row[2],
            "proof_digest": row[3],
            "review_receipt": None if row[4] == "revoked" else row[5],
            "confirmed": False,
            "requires_confirmation": True,
            "model_calls": 0,
        }

    def review(self, scope, speaker, proposal_id, *, accepted: bool, receipt: str, independent: bool, authorized: bool):
        if authorized is not True or independent is not True or self.lex.read_only or type(accepted) is not bool:
            raise PermissionError("independent host review required")
        for v in (scope, speaker, proposal_id, receipt):
            _identifier(v)
        state = "reviewed" if accepted else "rejected"
        with self.lex._db() as db:
            row = db.execute(
                """SELECT state,receipt,review_receipt FROM lexical_model_proposals
                           WHERE scope=? AND speaker=? AND proposal_id=?""",
                (scope, speaker, proposal_id),
            ).fetchone()
            if row is None or row[0] == "revoked" or row[1] == receipt:
                raise LeaseConflict("unusable proposal or non-independent receipt")
            if db.execute("SELECT 1 FROM lexical_model_proposals WHERE receipt=?", (receipt,)).fetchone():
                raise LeaseConflict("generator receipt cannot be independent review")
            if row[0] != "pending":
                if (row[0], row[2]) == (state, receipt):
                    return False
                raise LeaseConflict("immutable review result")
            try:
                db.execute(
                    "UPDATE lexical_model_proposals SET state=?,review_receipt=? WHERE proposal_id=?",
                    (state, receipt, proposal_id),
                )
            except sqlite3.IntegrityError as exc:
                raise LeaseConflict("duplicate review receipt") from exc
            return True


def revoke_in_db(db, scope, speaker, source):
    """Caller holds the same lexicon withdrawal transaction."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lexical_model_proposals'").fetchone():
        return 0
    ids = tuple(
        r[0]
        for r in db.execute(
            """SELECT p.proposal_id FROM lexical_model_proposals p
        JOIN lexical_model_sources s ON p.proposal_id=s.proposal_id
        WHERE p.scope=? AND p.speaker=? AND s.source=?""",
            (scope, speaker, source),
        )
    )
    for p in ids:
        db.execute(
            """UPDATE lexical_model_proposals SET term=NULL,contexts=NULL,meaning=NULL,
            state='revoked' WHERE proposal_id=?""",
            (p,),
        )
        db.execute("DELETE FROM lexical_model_sources WHERE proposal_id=?", (p,))
    return len(ids)
