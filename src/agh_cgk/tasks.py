"""Host-owned, per-user task ledger. No tool execution, network or automatic promotion."""

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from .composition import Contract, ablate, plans, search, subgoals
from .experiments import Design, contrasts
from .exploration import Experiment, adaptive_point, next_point, transitions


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
            db.execute("""CREATE TABLE IF NOT EXISTS monitoring(
                project TEXT,goal TEXT,sample TEXT,old TEXT,new TEXT,baseline INTEGER,candidate INTEGER,retired INTEGER,
                PRIMARY KEY(project,sample))""")
            db.execute("""CREATE INDEX IF NOT EXISTS by_strategy ON monitoring(project,goal,old,new)""")
            db.execute("""CREATE TABLE IF NOT EXISTS policy_costs(
                project TEXT,family TEXT,batch TEXT,independent INTEGER,fixed INTEGER,adaptive INTEGER,
                PRIMARY KEY(project,batch))""")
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
                for table in ("facts", "attempts", "trials", "monitoring", "policy_costs"):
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
            self._unused_monitor(db, task.project, task.sample)
            if db.execute("SELECT 1 FROM trials WHERE project=? AND sample=?", (task.project, task.sample)).fetchone():
                raise ValueError("held-out sample")
            db.execute("INSERT INTO attempts VALUES(?,?,?,?,?)", (*key, strategy, problem))

    @staticmethod
    def _probe_prefix(goal, strategy):
        return "probe-v1:" + sha256(repr((goal, strategy)).encode()).hexdigest() + ":"

    def _points(self, db, project, goal, strategy):
        prefix = self._probe_prefix(goal, strategy)
        rows = db.execute(
            """SELECT sample, problem FROM attempts
            WHERE project=? AND goal=? AND strategy=? AND sample GLOB ?""",
            (project, goal, strategy, prefix + "*"),
        )
        points = {}
        for sample, problem in rows:
            suffix = sample[len(prefix) :]
            if suffix.isascii() and suffix.isdecimal() and str(int(suffix)) == suffix:
                points[int(suffix)] = problem is None
        return points

    def explore(self, project, goal, strategy, *, low, high, sources=()):
        """Choose one new input. Sources are explicit compatible (goal, strategy) pairs."""
        _check(project, goal, strategy)
        if type(low) is not int or type(high) is not int or not 0 <= low <= high < 2**63:
            raise ValueError("invalid integer domain")
        sources = tuple(sources)
        if len(sources) > 8 or any(type(pair) is not tuple or len(pair) != 2 for pair in sources):
            raise ValueError("expected up to eight source pairs")
        with self._db() as db:
            known = self._points(db, project, goal, strategy)
            histories = []
            for name, version in sources:
                _check(name, version)
                if name == goal:
                    raise ValueError("expected a different source goal")
                histories.append((name, self._points(db, project, name, version)))
        choice = next_point({x: y for x, y in known.items() if low <= x <= high}, low, high, histories)
        if choice is None:
            return None
        value, reason, source = choice
        return Experiment(goal, value, reason, self._probe_prefix(goal, strategy) + str(value), source)

    def next_experiment(self, project, strategy, *, targets, groups, low, high, transfer=False):
        """Find one transition per leaf. Transfer is opt-in for compatible axes only."""
        _check(project, strategy)
        leaves = sorted(subgoals(targets, groups, frozenset()))
        if len(leaves) > 64 or (type(transfer) is not bool and not (type(transfer) is str and transfer == "adaptive")):
            raise ValueError("expected up to 64 goals and transfer False, True or adaptive")
        if type(low) is not int or type(high) is not int or not 0 <= low <= high < 2**63:
            raise ValueError("invalid integer domain")
        _check(*leaves)
        with self._db() as db:
            observed = {
                name: {x: y for x, y in self._points(db, project, name, strategy).items() if low <= x <= high}
                for name in leaves
            }
        completed = [name for name, history in observed.items() if transitions(history)]
        # Finish a bracketed change before starting another goal. Prefer
        # coverage elsewhere over repeatedly sampling a uniform region.
        priority = {"boundary": 0, "transfer": 1, "endpoint": 2, "coverage": 3}
        choices = []
        for name, points in observed.items():
            if name in completed:
                continue
            if transfer == "adaptive":
                choice = adaptive_point(points, low, high, [(source, observed[source]) for source in completed])
            else:
                sources = [(source, observed[source]) for source in completed[:8]] if transfer else []
                choice = next_point(points, low, high, sources)
            if choice:
                value, reason, source = choice
                experiment = Experiment(name, value, reason, self._probe_prefix(name, strategy) + str(value), source)
                choices.append(
                    ((priority[reason], len(points) if reason == "coverage" else -len(points), name), experiment)
                )
        if choices:
            return min(choices, key=lambda item: item[0])[1]
        return None

    def boundaries(self, project, goal, strategy):
        _check(project, goal, strategy)
        with self._db() as db:
            points = self._points(db, project, goal, strategy)
        return [(x, x + 1) for x in transitions(points)]

    def experiment(self, project, goal, strategy, dataset, design: Design, evaluate, *, budget=32):
        """Run at most budget new cells. Valid observations survive an interrupted sweep."""
        _check(project, goal, strategy, dataset)
        if not isinstance(design, Design) or type(budget) is not int or not 0 <= budget <= 512:
            raise ValueError("expected a design and a budget of 0..512")
        cases = {design.sample(dataset, c): c for c in design.cases()}
        results = {}
        with self._db() as db:
            for sample in cases:
                row = db.execute(
                    "SELECT strategy,problem FROM attempts WHERE project=? AND goal=? AND sample=?",
                    (project, goal, sample),
                ).fetchone()
                if row:
                    if row[0] != strategy:
                        raise ValueError("use a separate goal for another strategy")
                    results[sample] = row[1] is None
                else:
                    self._unused_monitor(db, project, sample)
                    if db.execute("SELECT 1 FROM trials WHERE project=? AND sample=?", (project, sample)).fetchone():
                        raise ValueError("held-out sample")
        for sample, case in cases.items():
            if not budget:
                break
            if sample in results:
                continue
            ok = evaluate(dict(case))
            if type(ok) is not bool:
                raise ValueError("expected a boolean experiment outcome")
            self.record(Task(project, goal, sample), strategy, passed=ok, problem=None if ok else "experiment_failure")
            results[sample] = ok
            budget -= 1
        return contrasts(design, dataset, results)

    def record_costs(self, project, family, batch, *, independent, fixed, adaptive):
        """One fresh matched suite. Only record runs with equally verified answers."""
        _check(project, family, batch)
        costs = (independent, fixed, adaptive)
        if any(type(v) is not int or not 1 <= v <= 10**9 for v in costs):
            raise ValueError("expected three positive call counts")
        with self._db() as db:
            db.execute("INSERT INTO policy_costs VALUES(?,?,?,?,?,?)", (project, family, batch, *costs))

    def policy(self, project, family):
        """Choose using completed prior suites only. Never enable transfer by default."""
        _check(project, family)
        with self._db() as db:
            rows = db.execute(
                """SELECT independent,fixed,adaptive FROM policy_costs
                WHERE project=? AND family=? ORDER BY rowid DESC LIMIT 16""",
                (project, family),
            ).fetchall()
        totals = tuple(sum(row[i] for row in rows) for i in range(3))
        # Use a conservative baseline on ties and require repeated savings.
        eligible = [0]
        if len(rows) >= 4:
            for i in (2, 1):
                wins = sum(row[i] < row[0] for row in rows)
                losses = sum(row[i] > row[0] for row in rows)
                if wins >= 3 and wins > losses and totals[i] < totals[0]:
                    eligible.append(i)
        best = min(eligible, key=totals.__getitem__)
        return {"transfer": (False, True, "adaptive")[best], "batches": len(rows), "calls": totals}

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
            WHERE NOT EXISTS (SELECT 1 FROM trials WHERE project=? AND goal=? AND old=f.strategy AND new=a.strategy)
            ORDER BY f.n DESC,a.n DESC,f.strategy,a.strategy,f.problem LIMIT 1""",
                (project, goal, project, goal),
            ).fetchone()

    def propose_transfer(self, project, goal, old, problem, *, allowed):
        """Suggest a previously verified alternative for a new goal, with its source goal."""
        _check(project, goal, old, problem)
        if isinstance(allowed, str):
            raise ValueError("supply a collection of compatible strategy IDs")
        compatible = set(allowed)
        _check(*compatible)
        with self._db() as db:
            # Local failures must match the source failure mode. A prior local
            # attempt or review of the alternative takes precedence over transfer.
            candidates = db.execute(
                """WITH history AS (SELECT * FROM attempts WHERE project=:project),
                failures AS (SELECT goal FROM history WHERE strategy=:old AND problem=:problem
                             GROUP BY goal HAVING count(*)>=2),
                alternatives AS (SELECT goal,strategy FROM history
                                 GROUP BY goal,strategy HAVING count(*)>=2 AND count(problem)=0),
                reviews AS (SELECT * FROM trials WHERE project=:project)
                SELECT r.new,r.goal FROM reviews r
                JOIN alternatives a ON a.goal=r.goal AND a.strategy=r.new
                WHERE r.old=:old AND r.goal<>:target AND r.goal IN failures AND :target IN failures
                AND NOT EXISTS (SELECT 1 FROM monitoring m WHERE m.project=:project AND m.goal=r.goal
                                AND m.old=r.old AND m.new=r.new AND m.retired=1)
                AND NOT EXISTS (SELECT 1 FROM history WHERE goal=:target AND strategy=r.new)
                AND NOT EXISTS (SELECT 1 FROM reviews WHERE goal=:target AND old=:old AND new=r.new)
                AND NOT EXISTS (
                    SELECT 1 FROM (
                        SELECT goal,sample FROM history UNION ALL SELECT goal,sample FROM reviews
                    ) AS evidence WHERE evidence.goal IN (r.goal,:target)
                    GROUP BY evidence.sample HAVING count(*)>1
                )
                GROUP BY r.new,r.goal HAVING count(*)=8 AND sum(r.candidate)=8
                ORDER BY sum(r.baseline),r.new,r.goal""",
                {"project": project, "target": goal, "old": old, "problem": problem},
            )
            # A failed first round closes a trial at four rows, so eight
            # successful candidates still require checking second-round wins.
            for new, source in candidates:
                if new not in compatible:
                    continue
                rows = db.execute(
                    """SELECT baseline,candidate FROM trials
                    WHERE project=? AND goal=? AND old=? AND new=? ORDER BY rowid""",
                    (project, source, old, new),
                ).fetchall()
                if self._pass(rows[:4]) and self._pass(rows[4:]):
                    return old, new, problem, source
        return None

    def compose(self, project, goal, old, problem, *, operations, evaluate, budget=32, available=None, required=None):
        """Replay recorded baseline samples through a pure, host-owned evaluator.

        The evaluator receives (sample ID, tuple of operation IDs). No stored
        transcripts, generated code, or access to the held-out trials is needed.
        """
        _check(project, goal, old, problem)
        if isinstance(operations, str) or type(budget) is not int or not 1 <= budget <= 256:
            raise ValueError("expected operations and a budget of 1..256 candidates")
        steps = tuple(operations)
        _check(*steps)
        if not 1 <= len(steps) <= 16 or len(set(steps)) != len(steps):
            raise ValueError("expected 1..16 distinct operations")
        with self._db() as db:
            rows = db.execute(
                """SELECT sample,problem FROM attempts WHERE project=? AND goal=? AND strategy=?
                   ORDER BY rowid DESC LIMIT 64""",
                (project, goal, old),
            ).fetchall()
            excluded = {
                row[0]
                for row in db.execute(
                    "SELECT new FROM trials WHERE project=? AND goal=? AND old=?", (project, goal, old)
                )
            }
        if sum(reason == problem for _, reason in rows) < 2 or not any(reason is None for _, reason in rows):
            raise ValueError("need two matching failures and at least one passing control")
        outcomes = {sample: reason is None for sample, reason in rows}
        candidates = None
        if available is not None or required is not None:
            if not isinstance(operations, dict) or not all(isinstance(op, Contract) for op in operations.values()):
                raise ValueError("planning requires operation contracts")
            candidates = plans(operations, available, required)
        return search(sorted(steps), outcomes, evaluate, excluded | {old}, budget, candidates=candidates)

    def probe_steps(self, project, goal, old, plan, evaluate):
        _check(project, goal, old)
        with self._db() as db:
            samples = db.execute(
                """SELECT sample FROM attempts WHERE project=? AND goal=? AND strategy=?
                ORDER BY rowid DESC LIMIT 64""",
                (project, goal, old),
            ).fetchall()
        if not samples:
            raise ValueError("missing discovery samples")
        return ablate(plan, [row[0] for row in samples], evaluate)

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
                self._unused_monitor(db, project, sample)
                key = (project, goal, sample)
                if db.execute("SELECT 1 FROM attempts WHERE project=? AND sample=?", (project, sample)).fetchone():
                    raise ValueError("discovery sample")
                if db.execute(
                    "SELECT 1 FROM trials WHERE project=? AND sample=? AND goal<>?", (project, sample, goal)
                ).fetchone():
                    raise ValueError("held-out sample from another goal")
                db.execute("INSERT INTO trials VALUES(?,?,?,?,?,?,?)", (*key, old, new, a, b))
            if not self._pass([(a, b) for _, a, b in batch]):
                return "rejected"
            return "eligible" if rows else "pending"

    @staticmethod
    def _unused_monitor(db, project, sample):
        if db.execute("SELECT 1 FROM monitoring WHERE project=? AND sample=?", (project, sample)).fetchone():
            raise ValueError("monitoring sample")

    def _performance(self, db, scope):
        reviewed = db.execute(
            """SELECT baseline,candidate FROM trials WHERE project=? AND goal=? AND old=? AND new=? ORDER BY rowid""",
            scope,
        ).fetchall()
        if len(reviewed) != 8 or not self._pass(reviewed[:4]) or not self._pass(reviewed[4:]):
            raise ValueError("requires two successful review rounds")
        recent = db.execute(
            """SELECT baseline,candidate,retired FROM monitoring WHERE project=? AND goal=? AND old=? AND new=?
            ORDER BY rowid DESC LIMIT 6""",
            scope,
        ).fetchall()
        return recent

    def performance(self, project, goal, old, new):
        """Read the recommendation only. The host retains release authority."""
        scope = (project, goal, old, new)
        _check(*scope)
        with self._db() as db:
            recent = self._performance(db, scope)
        return {
            "recommended": old if recent and recent[0][2] else new,
            "samples": len(recent),
            "regressions": sum(a and not b for a, b, _ in recent),
            "wins": sum(b and not a for a, b, _ in recent),
            "joint_failures": sum(not a and not b for a, b, _ in recent),
        }

    def monitor(self, task: Task, old, new, *, baseline, candidate):
        """Two paired regressions in six fresh observations retire the recommendation."""
        _check(old, new)
        if type(baseline) is not bool or type(candidate) is not bool:
            raise ValueError("expected paired boolean outcomes")
        scope = (task.project, task.goal, old, new)
        with self._db() as db:
            recent = self._performance(db, scope)
            if recent and recent[0][2]:
                raise ValueError("retired strategy pair")
            key = (task.project, task.sample)
            self._unused_monitor(db, *key)
            for table in ("attempts", "trials"):
                if db.execute(f"SELECT 1 FROM {table} WHERE project=? AND sample=?", key).fetchone():
                    raise ValueError("monitoring requires a fresh sample")
            retired = sum(a and not b for a, b, _ in recent[:5]) + int(baseline and not candidate) >= 2
            db.execute(
                "INSERT INTO monitoring VALUES(?,?,?,?,?,?,?,?)",
                (task.project, task.goal, task.sample, old, new, baseline, candidate, retired),
            )
            return old if retired else new

    @staticmethod
    def _pass(rows):
        return all(b for a, b in rows) and sum(not a for a, b in rows) >= 3
