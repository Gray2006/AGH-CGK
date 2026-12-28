"""Host-owned, per-user task ledger. No tool execution, network or automatic promotion."""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path


def _check(*fields):
    if any(type(v) is not str or not v.strip() or v != v.strip() or len(v) > 256 for v in fields):
        raise ValueError("expected nonempty trimmed fields up to 256 characters")


@dataclass(frozen=True)
class Task:
    project: str
    goal: str
    sample: str

    def __post_init__(self):
        _check(self.project, self.goal, self.sample)


@dataclass(frozen=True)
class Fact:
    subject: str
    relation: str
    value: str
    source: str
    at: int

    def __post_init__(self):
        _check(self.subject, self.relation, self.value, self.source)
        if type(self.at) is not int or not 0 <= self.at < 2**63:
            raise ValueError("invalid timestamp")


class TaskLedger:
    """Use one protected SQLite file per principal. All timestamps are host UTC milliseconds."""

    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS facts(
            project TEXT,subject TEXT,relation TEXT,value TEXT,source TEXT,at INTEGER,
            PRIMARY KEY(project,subject,relation,at))""")
            db.execute("""CREATE TABLE IF NOT EXISTS attempts(
            project TEXT,goal TEXT,sample TEXT,strategy TEXT,problem TEXT,
            PRIMARY KEY(project,goal,sample))""")
            db.execute("""CREATE TABLE IF NOT EXISTS trials(
            project TEXT,goal TEXT,sample TEXT,old TEXT,new TEXT,baseline INTEGER,candidate INTEGER,
            PRIMARY KEY(project,goal,sample))""")
            yield db

    def remember(self, project: str, fact: Fact):
        _check(project)
        with self._db() as db:
            db.execute(
                "INSERT INTO facts VALUES(?,?,?,?,?,?)",
                (project, fact.subject, fact.relation, fact.value, fact.source, fact.at),
            )

    def recall(self, project, subject, relation, *, as_of):
        _check(project, subject, relation)
        with self._db() as db:
            row = db.execute(
                """SELECT subject,relation,value,source,at FROM facts WHERE
            project=? AND subject=? AND relation=? AND at<=? ORDER BY at DESC LIMIT 1""",
                (project, subject, relation, as_of),
            ).fetchone()
            return Fact(*row) if row else None

    def forget(self, project, subject=None, relation=None):
        _check(project)
        with self._db() as db:
            if subject is not None or relation is not None:
                _check(subject, relation)
                db.execute(
                    "DELETE FROM facts WHERE project=? AND subject=? AND relation=?", (project, subject, relation)
                )
            else:
                for table in ("facts", "attempts", "trials"):
                    db.execute(f"DELETE FROM {table} WHERE project=?", (project,))

    def plan(self, task: Task, graph):
        return [(s.skill_id, s.version) for s in graph.relevant(task.goal)]

    def record(self, task: Task, strategy, *, passed, problem=None):
        """Store an opaque failure category, never the full task transcript."""
        _check(strategy)
        if type(passed) is not bool or passed != (problem is None):
            raise ValueError("supply a problem only on failure")
        if problem is not None:
            _check(problem)
        key = (task.project, task.goal, task.sample)
        with self._db() as db:
            if db.execute("SELECT 1 FROM trials WHERE project=? AND goal=? AND sample=?", key).fetchone():
                raise ValueError("held-out sample")
            db.execute("INSERT INTO attempts VALUES(?,?,?,?,?)", (*key, strategy, problem))

    def propose(self, project, goal):
        """Nominate only observed alternatives. Never convert a nomination to authority."""
        _check(project, goal)
        with self._db() as db:
            return db.execute(
                """WITH history AS (SELECT * FROM attempts WHERE project=? AND goal=?),
            failures AS (SELECT strategy,problem,count(*) n FROM history
            WHERE problem IS NOT NULL GROUP BY strategy,problem HAVING count(*)>=2),
            alternatives AS (SELECT strategy,count(*) n FROM history
            GROUP BY strategy HAVING count(*)>=2 AND count(problem)=0)
            SELECT f.strategy,a.strategy,f.problem FROM failures f CROSS JOIN alternatives a
            ORDER BY f.n DESC,a.n DESC,f.strategy,a.strategy,f.problem LIMIT 1""",
                (project, goal),
            ).fetchone()

    def review(self, project, goal, old, new, batch):
        """One host-verified paired batch. Two clean rounds grant eligibility for external review only."""
        _check(project, goal, old, new)
        batch = list(batch)
        if old == new or len(batch) != 4:
            raise ValueError("need four paired tests of distinct strategies")
        scope = (project, goal, old, new)
        with self._db() as db:
            rows = db.execute(
                """SELECT baseline,candidate FROM trials
                WHERE project=? AND goal=? AND old=? AND new=? ORDER BY rowid""",
                scope,
            ).fetchall()
            if len(rows) >= 8 or (rows and not self._pass(rows)):
                raise ValueError("closed trial")
            for sample, a, b in batch:
                _check(sample)
                if type(a) is not bool or type(b) is not bool:
                    raise ValueError("expected boolean outcomes")
                key = (project, goal, sample)
                if db.execute("SELECT 1 FROM attempts WHERE project=? AND goal=? AND sample=?", key).fetchone():
                    raise ValueError("discovery sample")
                db.execute("INSERT INTO trials VALUES(?,?,?,?,?,?,?)", (*key, old, new, a, b))
            if not self._pass([(a, b) for _, a, b in batch]):
                return "rejected"
            return "eligible" if rows else "pending"

    @staticmethod
    def _pass(rows):
        return all(b for a, b in rows) and sum(not a for a, b in rows) >= 3
