import os
import sqlite3
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Event, Thread

import pytest

from agh_cgk.background import SkillStore, Worker
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

ROOT = Path(__file__).resolve().parents[2]
FEED = (ROOT / "examples/topics.jsonl").read_text(encoding="utf8")
KEY = "skill:星桥"


@pytest.fixture
def parts(tmp_path):
    feed = tmp_path / "topics.jsonl"
    feed.write_text(FEED, encoding="utf8")
    store = SkillStore(tmp_path / "user.sqlite")
    return store, feed


def due(store):
    with store.transaction() as db:
        db.execute("UPDATE jobs SET due=0")


def test_independent_processes(parts):
    store, feed = parts
    env = dict(os.environ, PYTHONPATH=os.pathsep.join([str(ROOT / "src"), os.getenv("PYTHONPATH", "")]), PYTHONUTF8="1")
    result = subprocess.check_output(
        [sys.executable, "-m", "agh_cgk.background", str(store.path), str(feed), "--once"], env=env
    )
    assert result.strip() == b"promoted"
    ctx = CGKContext()
    store.refresh(ctx)
    version = ctx.skills.active(KEY).version
    assert ctx.skills.relevant("关于星桥")[0].artifact.startswith("星桥")
    assert store.record_outcome(KEY, version, sample_id="z", passed=False) == {"rolled_back": False}
    assert store.record_outcome(KEY, version, sample_id="z", passed=False)["duplicate"]
    store.record_outcome(KEY, version, sample_id="a", passed=False)
    script = f"""from agh_cgk.background import SkillStore
s=SkillStore({str(store.path)!r})
assert s.record_outcome({KEY!r},{version!r},sample_id="b",passed=False)["suspended"]
"""
    subprocess.run([sys.executable, "-c", script], env=env, check=True)
    store.refresh(ctx)
    assert not ctx.skills.relevant("星桥")
    assert ctx.store.verify() and not ctx.store.check_recorded_digests()


def test_replay_after_restart(parts):
    store, feed = parts
    worker = Worker(store, feed)
    assert worker.tick() == "promoted"
    assert worker.tick() == "idle"
    due(store)
    assert worker.tick() == "unchanged"
    feed.write_text(FEED.replace("PQ741", "ZX938"), encoding="utf8")
    due(store)
    assert worker.tick() == "pending_evaluation"
    worker = Worker(store, feed, replay=lambda c: True, contract=lambda c: True)
    due(store)
    assert worker.tick() == "promoted"
    ctx = CGKContext()
    store.refresh(ctx)
    active = ctx.skills.active(KEY)
    assert "ZX938" in active.artifact
    for i in range(3):
        with store.edit() as loop:
            result = loop.record_outcome(KEY, active.version, sample_id=str(i), passed=False)
            assert loop.ctx.store.verify() and not loop.ctx.store.check_recorded_digests()
    assert result["rolled_back"]
    store.refresh(ctx)
    assert ctx.skills.active(KEY).version == active.parent_version
    feed.write_text(FEED.replace("PQ741", "ZX938").replace("测试手册", "新版测试手册"), encoding="utf8")
    due(store)
    assert worker.tick() == "previously_rolled_back"


def test_concurrent_writers(parts):
    store, feed = parts
    with ThreadPoolExecutor(4) as pool:
        stages = list(pool.map(lambda _: Worker(store, feed).tick(), range(4)))
    assert sorted(stages) == ["idle"] * 3 + ["promoted"]
    ctx = CGKContext()
    store.refresh(ctx)
    version = ctx.skills.active(KEY).version
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda i: store.record_outcome(KEY, version, sample_id=str(i), passed=True), range(8)))
    store.refresh(ctx)
    assert len(ctx.skills.active(KEY).outcomes) == 8


def test_failure_is_atomic(parts):
    store, feed = parts
    assert Worker(store, feed).tick() == "promoted"
    with pytest.raises(RuntimeError), store.edit() as loop:
        loop.ctx.skills.get(KEY).pending_recheck = True
        raise RuntimeError
    ctx = CGKContext()
    store.refresh(ctx)
    assert ctx.skills.relevant("星桥")
    with sqlite3.connect(store.path) as db:
        db.execute("UPDATE snapshot SET body='{}'")
    with pytest.raises(ValueError, match="damaged"):
        store.refresh(ctx)
    assert ctx.skills.relevant("星桥")


def test_background_stop_and_retry(parts):
    store, feed = parts
    worker = Worker(store, feed)
    feed.write_text(FEED.splitlines()[0], encoding="utf8")
    assert worker.tick() == "unresolved evidence"
    assert store.status()[0][2] == 1
    assert worker.tick() == "idle"
    feed.write_text(FEED, encoding="utf8")
    due(store)
    stop = Event()
    thread = Thread(target=worker.run, args=(stop, 1), daemon=True)
    thread.start()
    try:
        for _ in range(100):
            if store.status()[0][1] == "promoted":
                break
            stop.wait(0.05)
        assert store.status()[0][1] == "promoted"
    finally:
        stop.set()
        thread.join(3)
    assert not thread.is_alive()


def test_allowed_topics_only(parts):
    store, feed = parts
    chat = RelationLayer(CGKContext(), skill_store=store, learning_topics=("星桥",))
    chat.converse(user_message="星桥是什么意思？", reply_text="待查")
    assert [r[0] for r in store.status()] == ["星桥"]
    assert Worker(store, feed).tick() == "promoted"
    chat.converse(user_message="星桥", reply_text="测试")
    assert chat.ctx.skills.relevant("星桥")
    assert len(store.status()) == 1


def test_unattended_updates_with_separate_acceptance_rules(parts, tmp_path):
    store, feed = parts
    checks = tmp_path / "rules.json"
    checks.write_text('{"星桥":["PQ741"]}', encoding="utf8")
    worker = Worker(store, feed, checks=checks)
    assert worker.tick() == "promoted"
    feed.write_text(FEED.replace("PQ741", "ZX938"), encoding="utf8")
    due(store)
    assert worker.tick() == "rejected"
    ctx = CGKContext()
    store.refresh(ctx)
    assert "PQ741" in ctx.skills.active(KEY).artifact
    feed.write_text(FEED.replace("交付日期", "提交日期"), encoding="utf8")
    due(store)
    assert worker.tick() == "promoted"
    store.refresh(ctx)
    assert "提交日期" in ctx.skills.active(KEY).artifact
    assert len(ctx.skills.get(KEY).versions) == 2


def test_no_private_jobs(parts):
    store, _ = parts
    ctx = CGKContext()

    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    chat = RelationLayer(ctx, skill_store=store, learning_topics=("星桥",))
    chat.converse(user_message="星桥是什么？", reply_text="无")
    assert store.status() == []


def test_malformed_feed_recovers(parts):
    store, feed = parts
    feed.write_text("[]", encoding="utf8")
    with pytest.raises(ValueError):
        Worker(store, feed).tick()
    feed.write_text(FEED, encoding="utf8")
    assert Worker(store, feed).tick() == "promoted"


def test_abrupt_process_exit_keeps_committed_state(parts):
    store, feed = parts
    assert Worker(store, feed).tick() == "promoted"
    script = """import sqlite3,os,sys
db=sqlite3.connect(sys.argv[1])
db.execute("BEGIN IMMEDIATE")
db.execute("UPDATE snapshot SET body='interrupted'")
db.execute("DELETE FROM jobs")
os._exit(17)
"""
    result = subprocess.run([sys.executable, "-c", script, str(store.path)], check=False)
    assert result.returncode == 17
    restored = SkillStore(store.path)
    ctx = CGKContext()
    restored.refresh(ctx)
    assert restored.status()[0][1] == "promoted"
    assert "PQ741" in ctx.skills.active(KEY).artifact


def test_conflicts_do_not_replace_working_version(parts):
    store, feed = parts
    worker = Worker(store, feed, replay=lambda c: True, contract=lambda c: True)
    assert worker.tick() == "promoted"
    due(store)
    feed.write_text(FEED.replace("PQ741", "ZX938", 2), encoding="utf8")
    assert worker.tick() == "unresolved evidence"
    ctx = CGKContext()
    store.refresh(ctx)
    assert "PQ741" in ctx.skills.active(KEY).artifact


def test_store_isolation_and_explicit_opt_out(parts, tmp_path):
    store, feed = parts
    assert Worker(store, feed).tick() == "promoted"
    other = SkillStore(tmp_path / "other.sqlite")
    chat = RelationLayer(CGKContext(), skill_store=other, learning_topics=("星桥",))
    chat.converse(user_message="星桥是什么意思？", reply_text="待查", learn_unknown=False)
    assert not chat.ctx.skills.relevant("星桥")
    assert not other.status()


def test_rule_invalidated_skill_requires_fresh_evidence_and_cannot_return(parts, tmp_path):
    store, feed = parts
    checks = tmp_path / "rules.json"
    checks.write_text('{"星桥":["PQ741"]}', encoding="utf8")
    worker = Worker(store, feed, checks=checks)
    assert worker.tick() == "promoted"
    checks.write_text('{"星桥":["ZX938"]}', encoding="utf8")
    due(store)
    assert worker.tick() == "suspended_by_checks"
    updated = FEED.replace("PQ741", "ZX938")
    feed.write_text(updated.splitlines()[0], encoding="utf8")
    due(store)
    assert worker.tick() == "suspended_by_checks"
    feed.write_text(updated, encoding="utf8")
    due(store)
    assert Worker(SkillStore(store.path), feed, checks=checks).tick() == "promoted"
    ctx = CGKContext()
    store.refresh(ctx)
    assert len(ctx.skills.get(KEY).versions) == 2
    new = ctx.skills.active(KEY)
    assert "ZX938" in new.artifact and new.parent_version is None
    for i in range(3):
        result = store.record_outcome(KEY, new.version, sample_id=str(i), passed=False)
    assert result["suspended"]
    due(store)
    assert worker.tick() == "suspended"
    store.refresh(ctx)
    assert not ctx.skills.relevant("星桥")


def test_rule_blocks_parent_even_when_active_passes(parts, tmp_path):
    store, feed = parts
    checks = tmp_path / "rules.json"
    checks.write_text('{"星桥":["PQ741"]}', encoding="utf8")
    worker = Worker(store, feed, checks=checks)
    assert worker.tick() == "promoted"
    feed.write_text(FEED.replace("交付日期", "提交日期"), encoding="utf8")
    due(store)
    assert worker.tick() == "promoted"
    checks.write_text('{"星桥":["提交日期"]}', encoding="utf8")
    due(store)
    assert worker.tick() == "unchanged"
    ctx = CGKContext()
    store.refresh(ctx)
    active = ctx.skills.active(KEY)
    for i in range(3):
        result = store.record_outcome(KEY, active.version, sample_id=str(i), passed=False)
    assert result["suspended"]
    store.refresh(ctx)
    assert not ctx.skills.relevant("星桥")


def test_duplicate_topics_keep_evidence(parts, monkeypatch):
    store, feed = parts
    feed.write_text('{"topic":" 测试 ","content":"A"}\n{"topic":"测试","content":"B"}', encoding="utf8")
    worker = Worker(store, feed)
    seen = []

    def learn(db, topic, rows, expected):
        seen.extend(r["content"] for r in rows)
        return "promoted"

    monkeypatch.setattr(worker, "_learn", learn)
    worker.tick()
    assert len(store.status()) == 1 and seen == ["A", "B"]


def test_idle_cache_rechecks_jobs_content_and_rules(parts, tmp_path, monkeypatch):
    store, feed = parts
    checks = tmp_path / "rules.json"
    checks.write_text("{}", encoding="utf8")
    feed.write_text('{"topic":"demo","content":"A"}', encoding="utf8")
    worker = Worker(store, feed, checks=checks)
    seen = []

    def learn(db, topic, rows, expected):
        seen.append((topic, rows, expected))
        return "promoted"

    monkeypatch.setattr(worker, "_learn", learn)
    assert worker.tick() == "promoted"
    assert worker.tick() == "idle"
    checks.write_text("[]", encoding="utf8")
    with pytest.raises(ValueError, match="acceptance rules"):
        worker.tick()
    checks.write_text('{"demo":"test"}', encoding="utf8")
    due(store)
    assert worker.tick() == "promoted" and seen[-1][-1] == "test"
    with store.transaction() as db:
        db.execute("DELETE FROM jobs")
    assert worker.tick() == "promoted"
    store.enqueue("other")
    assert worker.tick() == "promoted" and seen[-1][0] == "other"
    stamp = feed.stat()
    feed.write_text('{"topic":"next","content":"B"}', encoding="utf8")
    os.utime(feed, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    assert worker.tick() == "promoted" and seen[-1][0] == "next"
    feed.write_text('{"topic":1}', encoding="utf8")
    with pytest.raises(ValueError, match="invalid local feed"):
        worker.tick()


def test_background_lazy_exports():
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
import sys
import agh_cgk.background as bg
assert "agh_cgk.loop" not in sys.modules
from agh_cgk.background import CGKContext, SkillCandidate, LocalCorpusRetriever
assert CGKContext is bg.CGKContext
assert SkillCandidate is bg.SkillCandidate
assert LocalCorpusRetriever is bg.LocalCorpusRetriever
""",
        ],
        check=True,
    )
