"""Single-user, local-only learning service. Each write is a SQLite transaction."""

import argparse
import hashlib
import json
import logging
import signal
import sqlite3
import threading
import time
from contextlib import closing, contextmanager
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path

# Preserve explicit imports of the historical module aliases without loading
# the learning stack for queue inspection or idle polls.
_LAZY = {
    "sha256_hex": ".adapters.agh_adapter",
    "CGKContext": ".loop",
    "LearningLoop": ".loop",
    "LocalCorpusRetriever": ".retrieval.real_sources.sources",
    "Skill": ".skills.graph",
    "SkillCandidate": ".skills.graph",
}
__all__ = ["SkillStore", "Worker", "db_savepoint", "main", *_LAZY]


def __getattr__(name):
    from importlib import import_module

    if name not in _LAZY:
        raise AttributeError(name)
    return getattr(import_module(_LAZY[name], __package__), name)


class SkillStore:
    """Use a dedicated, trusted SQLite file per user. Never deserialize executable objects."""

    def __init__(self, path):
        self.path = Path(path)
        self._snapshot_cache = None  # validated immutable template, never shared with a context
        if not self.path.exists():
            self.path.touch(mode=0o600, exist_ok=True)
        with self.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS snapshot(id INTEGER PRIMARY KEY, body TEXT, digest TEXT)")
            db.execute("""CREATE TABLE IF NOT EXISTS jobs(topic TEXT PRIMARY KEY, due REAL,
                         failures INTEGER DEFAULT 0, stage TEXT DEFAULT 'queued', fingerprint TEXT DEFAULT '')""")

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    @staticmethod
    def _decode(row, cache=None):
        if row is None:
            return None, {}, 0
        body, digest = row
        if hashlib.sha256(body.encode()).hexdigest() != digest:
            raise ValueError("damaged skill snapshot")
        if cache is not None and cache[0] == digest:
            return cache
        from .adapters.agh_adapter import sha256_hex
        from .skills.graph import Skill, SkillCandidate

        data = json.loads(body)
        if data["schema"] != 1:
            raise ValueError("unknown snapshot format")
        skills = {}
        for key, raw in data["skills"].items():
            versions = {v: SkillCandidate(**c) for v, c in raw.pop("versions").items()}
            skill = Skill(versions=versions, **raw)
            if key != skill.skill_id or (skill.active_version is not None and skill.active_version not in versions):
                raise ValueError("invalid active skill")
            for v, c in versions.items():
                if (
                    v != c.version
                    or key != c.skill_id
                    or c.artifact_hash != sha256_hex({"artifact": c.artifact})
                    or (c.parent_version is not None and c.parent_version not in versions)
                ):
                    raise ValueError("invalid skill version")
            skills[key] = skill
        return digest, skills, data["sequence"]

    @staticmethod
    def _apply(snapshot, ctx, *, clone=True):
        digest, skills, sequence = snapshot
        if digest is not None:
            if getattr(ctx.skills, "_restored_digest", None) != digest:
                metadata = {
                    k: {
                        "active": s.active_version,
                        "versions": {v: {**c.to_event_payload(), "status": c.status} for v, c in s.versions.items()},
                    }
                    for k, s in skills.items()
                }
                ctx.emit(
                    "skill.restored",
                    {"skills": metadata, "snapshot_digest": digest},
                    idempotency_key=f"restore:{digest}:{len(ctx.store.events)}",
                )
                ctx.skills._restored_digest = digest
            ctx.loop_sequence = max(ctx.loop_sequence, sequence)
        # Preserve the old replacement semantics even if a caller modified its local graph.
        ctx.skills._skills = (
            {
                key: replace(
                    skill,
                    history=list(skill.history),
                    versions={
                        v: replace(
                            candidate,
                            outcomes=deepcopy(candidate.outcomes),
                            verified_checks=deepcopy(candidate.verified_checks),
                        )
                        for v, candidate in skill.versions.items()
                    },
                )
                for key, skill in skills.items()
            }
            if clone
            else skills
        )

    @staticmethod
    def _restore(db, ctx):
        SkillStore._apply(
            SkillStore._decode(db.execute("SELECT body,digest FROM snapshot WHERE id=1").fetchone()), ctx, clone=False
        )

    def _read_snapshot(self):
        with closing(sqlite3.connect(self.path, timeout=10)) as db:
            row = db.execute("SELECT body,digest FROM snapshot WHERE id=1").fetchone()
        snapshot = self._decode(row, self._snapshot_cache)
        self._snapshot_cache = snapshot
        return snapshot

    def research_state(self) -> tuple[dict[str, bool], set[str]]:
        """Read active failure flags and suspended IDs from the same verified snapshot."""
        _, skills, _ = self._read_snapshot()
        flags = {
            key: list(skill.versions[skill.active_version].outcomes.values())[-2:] == [False, False]
            for key, skill in skills.items()
            if not skill.pending_recheck
            and skill.active_version
            and skill.versions[skill.active_version].status == "promoted"
        }

        return flags, {key for key, skill in skills.items() if skill.pending_recheck}

    def active_failure_flags(self) -> dict[str, bool]:
        return self.research_state()[0]

    def active_keys(self):
        return set(self.active_failure_flags())

    @staticmethod
    def _save(db, ctx):
        # Insertion order of evaluation IDs determines the consecutive-failure window.
        body = json.dumps(
            {
                "schema": 1,
                "sequence": ctx.loop_sequence,
                "skills": {k: asdict(s) for k, s in ctx.skills._skills.items()},
            },
            ensure_ascii=False,
        )
        db.execute("INSERT OR REPLACE INTO snapshot VALUES(1,?,?)", (body, hashlib.sha256(body.encode()).hexdigest()))

    def refresh(self, ctx):
        """Replace the context's in-memory skills before the next conversation turn."""
        self._apply(self._read_snapshot(), ctx)

    @contextmanager
    def edit(self):
        from .loop import CGKContext, LearningLoop

        with self.transaction() as db:
            ctx = CGKContext()
            self._restore(db, ctx)
            yield LearningLoop(ctx)
            self._save(db, ctx)

    def record_outcome(self, skill_id, version, *, sample_id, passed):
        from .loop import CGKContext, LearningLoop

        with self.transaction() as db:
            ctx = CGKContext()
            self._restore(db, ctx)
            result = LearningLoop(ctx).record_outcome(skill_id, version, sample_id=sample_id, passed=passed)
            self._save(db, ctx)
            if result.get("rolled_back") or result.get("suspended"):
                db.execute(
                    "UPDATE jobs SET fingerprint='',stage=? WHERE topic=?",
                    ("suspended" if result.get("suspended") else "rolled_back", skill_id.removeprefix("skill:")),
                )
            return result

    def enqueue(self, topic):
        topic = topic.strip()
        if not 2 <= len(topic) <= 80 or ":" in topic:
            raise ValueError("expected a short public topic")
        with self.transaction() as db:
            db.execute("INSERT OR IGNORE INTO jobs(topic,due) VALUES(?,0)", (topic,))

    def status(self):
        with closing(sqlite3.connect(self.path)) as db:
            return db.execute("SELECT topic,stage,failures,due FROM jobs ORDER BY due,topic").fetchall()


class Worker:
    def __init__(self, store, corpus, *, interval=3600, replay=None, contract=None, checks=None):
        if not 1 <= interval <= 86400:
            raise ValueError("interval must be 1..86400 seconds")
        self.store = store
        self.corpus = Path(corpus)
        self.interval = interval
        self.replay = replay
        self.contract = contract
        self.checks = Path(checks) if checks else None
        self._validated_feed = None

    def _idle(self, topics):
        # A concurrent worker may have changed the queue or removed a topic.
        # Check both conditions in one snapshot, then reselect under the normal
        # transaction on any miss. Never cache job state or evidence.
        with self.store.transaction() as db:
            if db.execute("SELECT 1 FROM jobs WHERE due<=? LIMIT 1", (time.time(),)).fetchone():
                return False
            return all(db.execute("SELECT 1 FROM jobs WHERE topic=?", (topic,)).fetchone() for topic in topics)

    def tick(self):
        """Discover topics from a trusted local feed. Process at most one due topic."""
        with self.corpus.open("rb") as stream:
            raw = stream.read(8_388_609)
        if len(raw) > 8_388_608:
            raise ValueError("local feed exceeds 8 MiB")
        # Read the independent rules once per tick, outside the write transaction.
        # Their content participates in the job fingerprint, not just the corpus.
        rules = None
        if self.checks:
            with self.checks.open("rb") as stream:
                raw_rules = stream.read(1_048_577)
            if len(raw_rules) > 1_048_576:
                raise ValueError("acceptance rules exceed 1 MiB")
            rules = json.loads(raw_rules)
            del raw_rules
            if not isinstance(rules, dict):
                raise ValueError("acceptance rules must be an object")
        digest = hashlib.sha256(raw).digest()
        cached = self._validated_feed
        if cached and cached[0] == digest and self._idle(cached[1]):
            return "idle"
        self._validated_feed = None
        rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
        del raw
        if len(rows) > 10000 or any(
            not isinstance(row, dict)
            or any(not isinstance(row.get(k, ""), str) for k in ("topic", "content", "uri", "claim", "type", "license"))
            for row in rows
        ):
            raise ValueError("invalid local feed")
        topics = dict.fromkeys(row.get("topic", "").strip() for row in rows)
        valid = tuple(t for t in topics if 2 <= len(t) <= 80 and ":" not in t)
        del topics
        if len(valid) <= 256:
            self._validated_feed = (digest, valid)
        with self.store.transaction() as db:
            db.executemany("INSERT OR IGNORE INTO jobs(topic,due) VALUES(?,0)", ((t,) for t in valid))
            job = db.execute(
                "SELECT topic,failures,fingerprint FROM jobs WHERE due<=? ORDER BY due,topic LIMIT 1", (time.time(),)
            ).fetchone()
            if not job:
                return "idle"
            topic, failures, previous = job
            selected = [r for r in rows if not r.get("topic") or r["topic"].strip() == topic]
            del rows
            expected = rules.get(topic) if rules is not None else None
            from .adapters.agh_adapter import sha256_hex

            fingerprint = sha256_hex({"rows": selected, "rules_enabled": rules is not None, "expected": expected})
            try:
                with db_savepoint(db):
                    stage = self._learn(db, topic, selected, expected) if fingerprint != previous else "unchanged"
            except Exception as exc:
                stage = "error:" + type(exc).__name__
            ok = stage in ("unchanged", "promoted")
            failures = 0 if ok else failures + 1
            delay = self.interval if ok else min(86400, self.interval * 2 ** min(failures, 8))
            db.execute(
                "UPDATE jobs SET stage=?,failures=?,due=?,fingerprint=? WHERE topic=?",
                (stage, failures, time.time() + delay, fingerprint if ok else "", topic),
            )
            return stage

    def _learn(self, db, topic, rows, expected=None):
        from .loop import CGKContext, LearningLoop
        from .retrieval.real_sources.sources import LocalCorpusRetriever

        ctx = CGKContext()
        self.store._restore(db, ctx)
        ctx.skills.replay_checker = self.replay
        ctx.skills.contract_checker = self.contract
        key = "skill:" + topic
        prior = ctx.skills.active(key)
        replacing = False
        if prior and ctx.skills.get(key).pending_recheck and prior.status != "invalidated":
            return "suspended"
        if self.checks:
            valid = (
                isinstance(expected, list)
                and bool(expected)
                and all(isinstance(x, str) and x.strip() for x in expected)
            )
            if not valid:
                if prior:
                    prior.status = "invalidated"
                    ctx.skills.get(key).pending_recheck = True
                    self.store._save(db, ctx)
                return "missing_checks"
            ctx.skills.replay_checker = lambda c: all(term in c.artifact for term in expected)
            ctx.skills.contract_checker = lambda c: topic in c.artifact and len(c.artifact) <= 600
            # Re-evaluate the active artifact when new independent rules arrive,
            # even if the data did not change. Do not silently use rejected knowledge.
            if prior:
                skill = ctx.skills.get(key)
                changed = False
                for candidate in skill.versions.values():
                    if candidate.status == "promoted" and not (
                        ctx.skills.replay_checker(candidate) and ctx.skills.contract_checker(candidate)
                    ):
                        candidate.status = "invalidated"
                        changed = True
                replacing = prior.status == "invalidated"
                if replacing:
                    skill.pending_recheck = True
                if changed:
                    self.store._save(db, ctx)
        if prior and ctx.skills.get(key).pending_recheck and not replacing:
            return "suspended"
        retriever = LocalCorpusRetriever.from_rows(rows)
        if prior:
            rejected = {v.artifact for v in ctx.skills.get(key).versions.values() if v.status == "rolled_back"}
            if any(row.get("claim") in rejected for row in rows):
                return "previously_rolled_back"
        loop = LearningLoop(ctx, retriever=retriever)
        if replacing:
            # Even a restored rule requires a fresh evidence pass. An invalid
            # parent must never become the automatic recovery target.
            ctx.skills.get(key).active_version = None
        result = loop.run_learning_cycle(question=f"关于{topic}，资料能共同证实什么？", query=topic, skill_id=key)
        if result.get("skill_v1", {}).get("promoted"):
            self.store._save(db, ctx)
            return "promoted"
        return "suspended_by_checks" if replacing else result.get("stage", "rejected")

    def run(self, stop, poll=10):
        if not 1 <= poll <= 3600:
            raise ValueError("poll must be 1..3600 seconds")
        while not stop.is_set():
            try:
                stage = self.tick()
                if stage != "idle":
                    logging.info("learning cycle %s", stage)
            except (OSError, ValueError, sqlite3.Error, AttributeError, TypeError, RecursionError) as exc:
                logging.error("learning unavailable: %s", type(exc).__name__)
            stop.wait(poll)


@contextmanager
def db_savepoint(db):
    db.execute("SAVEPOINT learn")
    try:
        yield
    except Exception:
        db.execute("ROLLBACK TO learn")
        raise
    finally:
        db.execute("RELEASE learn")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("corpus")
    parser.add_argument("--interval", type=int, default=3600)
    parser.add_argument("--poll", type=int, default=10)
    parser.add_argument("--checks", help="Trusted JSON map from topics to required answer fragments")
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    worker = Worker(SkillStore(args.database), args.corpus, interval=args.interval, checks=args.checks)
    if args.once:
        print(worker.tick())
        return
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    worker.run(stop, args.poll)


if __name__ == "__main__":
    main()
