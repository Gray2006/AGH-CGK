"""Durable host-owned task graph; prepares work, never executes tools itself."""

import hashlib
import json
import sqlite3
from contextlib import closing, contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path

from ..runtime.budget import LeaseConflict, _identifier, _integer


@dataclass(frozen=True)
class Step:
    name: str
    depends_on: tuple[str, ...] = ()
    kind: str = "read"
    estimated_ms: int = 0

    def __post_init__(self):
        _identifier(self.name)
        if self.kind not in ("read", "compute", "effect"):
            raise ValueError("invalid step kind")
        _integer(self.estimated_ms)
        if type(self.depends_on) is not tuple or len(set(self.depends_on)) != len(self.depends_on):
            raise ValueError("unique dependencies required")
        for dep in self.depends_on:
            _identifier(dep)
        if self.name in self.depends_on:
            raise ValueError("self dependency")


def _validate(steps):
    rows = tuple(steps)
    if not 1 <= len(rows) <= 256 or any(type(s) is not Step for s in rows):
        raise ValueError("bounded task graph required")
    by = {s.name: s for s in rows}
    if len(by) != len(rows):
        raise ValueError("duplicate step")
    visited = set()
    active = set()
    order = []

    def visit(name):
        if name in active or name not in by:
            raise ValueError("cyclic or missing dependency")
        if name in visited:
            return
        active.add(name)
        for dep in by[name].depends_on:
            visit(dep)
        active.remove(name)
        visited.add(name)
        order.append(name)

    for name in sorted(by):
        visit(name)
    return by, tuple(order)


def critical_path(steps):
    """Longest dependency chain by host estimates; not a runtime guarantee."""
    by, order = _validate(steps)
    earliest = {}
    paths = {}
    for name in order:
        s = by[name]
        best = max(s.depends_on, key=lambda d: (earliest[d], d), default=None)
        earliest[name] = s.estimated_ms + (earliest[best] if best else 0)
        paths[name] = (*paths[best], name) if best else (name,)
    final = max(order, key=lambda n: (earliest[n], n))
    return {"estimated_ms": earliest[final], "steps": paths[final]}


class TaskPlanner:
    """A separate checkpoint for each frozen host-authorized plan.

    Pending steps can become ready only after their dependencies have verified
    success receipts. Dispatched/unknown work must be reconciled, never replayed.
    Invalidating evidence blocks dependent steps instead of undoing real effects.
    """

    def __init__(self, path: Path):
        self.path = Path(path)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_plans(
                plan TEXT PRIMARY KEY,scope TEXT NOT NULL,spec TEXT NOT NULL,digest TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_steps(
                plan TEXT NOT NULL,name TEXT NOT NULL,state TEXT NOT NULL,
                receipt TEXT UNIQUE,PRIMARY KEY(plan,name))""")
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_step_guards(
                plan TEXT NOT NULL,name TEXT NOT NULL,claims TEXT NOT NULL,digest TEXT NOT NULL,
                checked_effective INTEGER,checked_known INTEGER,PRIMARY KEY(plan,name))""")
            db.execute("""CREATE TABLE IF NOT EXISTS cognitive_step_trials(
                plan TEXT NOT NULL,name TEXT NOT NULL,receipt TEXT UNIQUE NOT NULL,PRIMARY KEY(plan,name))""")
            db.execute("CREATE TABLE IF NOT EXISTS experience_trial_stale(receipt TEXT PRIMARY KEY)")

    @contextmanager
    def _db(self):
        with closing(sqlite3.connect(self.path, timeout=15)) as db, db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("BEGIN IMMEDIATE")
            yield db

    def create(self, plan, scope, steps, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorized host plan required")
        _identifier(plan)
        _identifier(scope)
        by, order = _validate(steps)
        spec = json.dumps([asdict(by[n]) for n in order], sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        digest = hashlib.sha256(spec.encode()).hexdigest()
        with self._db() as db:
            row = db.execute("SELECT scope,spec,digest FROM cognitive_plans WHERE plan=?", (plan,)).fetchone()
            if row:
                if row != (scope, spec, digest):
                    raise LeaseConflict("frozen plan changed")
                return digest
            db.execute("INSERT INTO cognitive_plans VALUES(?,?,?,?)", (plan, scope, spec, digest))
            db.executemany("INSERT INTO cognitive_steps VALUES(?,?,'pending',NULL)", ((plan, n) for n in order))
        return digest

    @staticmethod
    def _load(db, plan, scope):
        for v in (plan, scope):
            _identifier(v)
        got = db.execute("SELECT scope,spec,digest FROM cognitive_plans WHERE plan=?", (plan,)).fetchone()
        if not got or got[0] != scope:
            raise LeaseConflict("plan scope or identity mismatch")
        if hashlib.sha256(got[1].encode()).hexdigest() != got[2]:
            raise LeaseConflict("frozen plan corrupted")
        by, order = _validate(
            Step(x["name"], tuple(x["depends_on"]), x["kind"], x["estimated_ms"]) for x in json.loads(got[1])
        )
        state = {
            name: (status, receipt)
            for name, status, receipt in db.execute(
                "SELECT name,state,receipt FROM cognitive_steps WHERE plan=?", (plan,)
            )
        }
        if set(state) != set(by):
            raise LeaseConflict("incomplete task checkpoint")
        if any(
            s not in ("pending", "dispatched", "unknown", "succeeded", "failed", "stale") for s, _ in state.values()
        ):
            raise LeaseConflict("invalid checkpoint state")
        return by, order, state

    @staticmethod
    def _walk(by, order, state):
        good = set()
        ready = []
        for name in order:
            status, receipt = state[name]
            deps_ok = all(d in good for d in by[name].depends_on)
            if status == "succeeded" and receipt is not None and deps_ok:
                good.add(name)
            elif status == "pending" and deps_ok:
                ready.append(name)
        return tuple(ready), good

    @classmethod
    def _ready(cls, by, order, state):
        return cls._walk(by, order, state)[0]

    def ready(self, plan, scope):
        with self._db() as db:
            return self._ready(*self._load(db, plan, scope))

    def dispatch(self, plan, scope, name, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("operation authorization is separate from plan creation")
        _identifier(name)
        with self._db() as db:
            by, order, state = self._load(db, plan, scope)
            if name not in self._ready(by, order, state):
                raise LeaseConflict("step is blocked or already dispatched")
            if db.execute("SELECT 1 FROM cognitive_step_guards WHERE plan=? AND name=?", (plan, name)).fetchone():
                raise LeaseConflict("evidence-bound step requires guarded dispatch")
            db.execute("UPDATE cognitive_steps SET state='dispatched' WHERE plan=? AND name=?", (plan, name))
            return by[name]

    def bind_guard(self, plan, scope, name, claims, *, authorized: bool):
        """Freeze a host-authorized evidence contract for a still-pending step."""
        from .decision import Claim

        if authorized is not True:
            raise PermissionError("explicit guard binding authority required")
        _identifier(name)
        rows = tuple(claims)
        if (
            not 1 <= len(rows) <= 16
            or any(type(c) is not Claim for c in rows)
            or len({c.slot for c in rows}) != len(rows)
        ):
            raise ValueError("bounded, unique typed evidence claims required")
        payload = json.dumps(
            [asdict(c) for c in sorted(rows, key=lambda c: c.slot)],
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        digest = hashlib.sha256(payload.encode()).hexdigest()
        with self._db() as db:
            _by, _order, state = self._load(db, plan, scope)
            if name not in state or state[name][0] != "pending":
                raise LeaseConflict("guard may only bind a pending step")
            old = db.execute(
                "SELECT claims,digest FROM cognitive_step_guards WHERE plan=? AND name=?", (plan, name)
            ).fetchone()
            if old:
                if old != (payload, digest):
                    raise LeaseConflict("guard is immutable")
                return digest
            db.execute("INSERT INTO cognitive_step_guards VALUES(?,?,?,?,NULL,NULL)", (plan, name, payload, digest))
        return digest

    def dispatch_guarded(self, world, plan, scope, name, *, effective_ms, known_ms, authorized: bool, indexed=False):
        """Validate evidence and mark dispatch in one local SQLite transaction.

        Host supplies its current timestamps and explicit action permission.
        This does not perform any action or guarantee an external effect.
        """
        from .decision import Claim
        from .world import WorldLedger

        if authorized is not True:
            raise PermissionError("separate per-step authorization required")
        if type(indexed) is not bool:
            raise ValueError("explicit indexed route flag required")
        if not isinstance(world, WorldLedger) or world.path.resolve() != self.path.resolve():
            raise ValueError("world and planner must share the protected database")
        _identifier(name)
        _integer(effective_ms)
        _integer(known_ms)
        if effective_ms > known_ms:
            raise ValueError("dispatch cannot use a future effective snapshot")
        with self._db() as db:
            by, order, state = self._load(db, plan, scope)
            if name not in self._ready(by, order, state):
                raise LeaseConflict("step is blocked or already dispatched")
            guard = db.execute(
                "SELECT claims,digest FROM cognitive_step_guards WHERE plan=? AND name=?", (plan, name)
            ).fetchone()
            if not guard or hashlib.sha256(guard[0].encode()).hexdigest() != guard[1]:
                raise LeaseConflict("missing or invalid guard")
            rows = tuple(Claim(tuple(c["slot"]), c["value"], tuple(c["support"])) for c in json.loads(guard[0]))
            if not 1 <= len(rows) <= 16 or len({c.slot for c in rows}) != len(rows):
                raise LeaseConflict("invalid guard claim set")
            latest = db.execute("SELECT max(recorded_ms) FROM world_facts WHERE scope=?", (scope,)).fetchone()[0]
            if latest is not None and latest > known_ms:
                raise LeaseConflict("guard dispatch requires current known evidence, not a historical snapshot")
            snapshot = world._resolve_in_db(
                db, scope, tuple(c.slot for c in rows), effective_ms=effective_ms, known_ms=known_ms, indexed=indexed
            )
            for claim in rows:
                current = snapshot[claim.slot]
                if (
                    current["state"] != "resolved"
                    or current["value"] != claim.value
                    or not set(claim.support) <= set(current["evidence"])
                ):
                    raise LeaseConflict("guard evidence changed or is no longer verified")
            db.execute(
                "UPDATE cognitive_step_guards SET checked_effective=?,checked_known=? WHERE plan=? AND name=?",
                (effective_ms, known_ms, plan, name),
            )
            db.execute("UPDATE cognitive_steps SET state='dispatched' WHERE plan=? AND name=?", (plan, name))
            return {"step": by[name], "guard_digest": guard[1], "effective_ms": effective_ms, "known_ms": known_ms}

    def mark_unknown(self, plan, scope, name, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("host recovery authorization required")
        _identifier(name)
        with self._db() as db:
            _, _, state = self._load(db, plan, scope)
            if name not in state or state[name][0] not in ("dispatched", "unknown"):
                raise LeaseConflict("step was not dispatched")
            db.execute("UPDATE cognitive_steps SET state='unknown' WHERE plan=? AND name=?", (plan, name))

    def recover_interrupted(self, plan, scope, names, *, worker_stopped: bool, authorized: bool):
        """Atomically mark only host-confirmed interrupted dispatches unknown.

        The host must identify the exact steps of a stopped worker. This does
        not discover worker ownership, cancel a live worker, or allow replay.
        Other concurrent steps must not be included in the request.
        """
        if authorized is not True or worker_stopped is not True:
            raise PermissionError("confirmed stopped worker and explicit host authorization required")
        if type(names) is not tuple or not 1 <= len(names) <= 256:
            raise ValueError("bounded tuple of interrupted steps required")
        for name in names:
            _identifier(name)
        if len(set(names)) != len(names):
            raise ValueError("duplicate interrupted step")
        with self._db() as db:
            _, _, state = self._load(db, plan, scope)
            if any(name not in state or state[name][0] not in ("dispatched", "unknown") for name in names):
                raise LeaseConflict("interrupted step was not dispatched")
            changed = tuple(name for name in names if state[name][0] == "dispatched")
            db.executemany(
                "UPDATE cognitive_steps SET state='unknown' WHERE plan=? AND name=?",
                ((plan, name) for name in changed),
            )
            return changed

    def settle(self, plan, scope, name, *, success: bool, receipt: str, verified: bool):
        if verified is not True or type(success) is not bool:
            raise PermissionError("independent verified outcome required")
        _identifier(name)
        _identifier(receipt)
        with self._db() as db:
            return self._settle_in_db(db, plan, scope, name, success, receipt)

    def _settle_in_db(self, db, plan, scope, name, success, receipt):
        new = "succeeded" if success else "failed"
        by, order, state = self._load(db, plan, scope)
        if name not in state:
            raise LeaseConflict("unknown step")
        if new == "succeeded" and not all(d in self._walk(by, order, state)[1] for d in by[name].depends_on):
            new = "stale"
        if state[name] == (new, receipt) or (success and state[name] == ("stale", receipt)):
            return False
        if state[name][0] not in ("dispatched", "unknown"):
            raise LeaseConflict("duplicate or conflicting outcome")
        try:
            db.execute(
                "UPDATE cognitive_steps SET state=?,receipt=? WHERE plan=? AND name=?", (new, receipt, plan, name)
            )
        except sqlite3.IntegrityError as exc:
            raise LeaseConflict("receipt already used") from exc
        return True

    def settle_with_trial(self, archive, plan, scope, name, trial, *, success: bool, verified: bool, authorized: bool):
        """Atomically retain a verified task outcome and its matching trial."""
        from .experience import ExperienceArchive, Trial

        if authorized is not True or verified is not True or type(success) is not bool:
            raise PermissionError("explicit verified outcome and learning permission required")
        if not isinstance(archive, ExperienceArchive) or archive.path.resolve() != self.path.resolve():
            raise ValueError("archive and planner must share protected database")
        if type(trial) is not Trial or trial.scope != scope or trial.outcome != ("pass" if success else "fail"):
            raise ValueError("trial must bind scope and actual outcome")
        _identifier(name)
        with self._db() as db:
            changed = self._settle_in_db(db, plan, scope, name, success, trial.receipt)
            state = db.execute("SELECT state FROM cognitive_steps WHERE plan=? AND name=?", (plan, name)).fetchone()[0]
            if state == "stale":
                return {"settled": changed, "trial_recorded": False, "reason": "stale_step"}
            recorded = archive._record_in_db(db, trial)
            old = db.execute(
                "SELECT receipt FROM cognitive_step_trials WHERE plan=? AND name=?", (plan, name)
            ).fetchone()
            if old is None:
                db.execute("INSERT INTO cognitive_step_trials VALUES(?,?,?)", (plan, name, trial.receipt))
            elif old != (trial.receipt,):
                raise LeaseConflict("step trial identity changed")
            return {"settled": changed, "trial_recorded": recorded, "reason": None}

    def invalidate(self, plan, scope, name, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("host invalidation authorization required")
        _identifier(name)
        with self._db() as db:
            by, order, state = self._load(db, plan, scope)
            if name not in state or state[name][0] not in ("succeeded", "stale"):
                raise LeaseConflict("only acknowledged success may become stale")
            # Stale does not mean execution failed or was undone.
            stale = {name}
            for step in order:
                if any(d in stale for d in by[step].depends_on):
                    stale.add(step)
            for step in stale:
                if state[step][0] == "succeeded":
                    db.execute("UPDATE cognitive_steps SET state='stale' WHERE plan=? AND name=?", (plan, step))
                    db.execute(
                        """INSERT OR IGNORE INTO experience_trial_stale
                        SELECT receipt FROM cognitive_step_trials WHERE plan=? AND name=?""",
                        (plan, step),
                    )
            return tuple(sorted(stale))

    def status(self, plan, scope):
        with self._db() as db:
            by, order, state = self._load(db, plan, scope)
            return {"steps": state, "ready": self._ready(by, order, state), "critical_path": critical_path(by.values())}
