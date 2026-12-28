import sqlite3

import pytest
from test_skill_lifecycle import CLAIM, TASK, learn

from agh_cgk.adapters.retrieval import RetrievalResult
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.tasks import Fact, Task, TaskLedger
from agh_cgk.user_relation import grounding
from agh_cgk.user_relation.notebook import LocalNotebook


@pytest.mark.parametrize(
    "msg",
    [
        "我喜欢咖啡，才怪。",
        "我喜欢用木片做书签，不过那是去年了。",
        "我喜欢研究ESP32，别记。",
        "我喜欢研究ABC123456。",
        "我喜欢研究ESP32，密码是AB12",
    ],
)
def test_no_capture(tmp_path, msg):
    assert LocalNotebook(tmp_path / "db", automatic=True).observe(msg, 1) is None
    assert not (tmp_path / "db").exists()


@pytest.mark.parametrize(
    ("msg", "ask", "answer"),
    [
        ("做书签我偏爱木片。", "你还记得我喜欢用什么做书签吗？", "木片。"),
        ("我喜欢研究ESP32。", "还记得我喜欢研究什么吗？", "ESP32。"),
    ],
)
def test_optional_capture(tmp_path, msg, ask, answer):
    assert LocalNotebook(tmp_path / "db", automatic=True).observe(msg, 1) == "observed"
    assert LocalNotebook(tmp_path / "db", automatic=True).handle(ask, 2) == ("recalled", answer)


def test_social_evidence():
    q = "第一次跑完马拉松，好开心。"
    for reply in ("你爸妈一定也替你高兴吧。", "教练在终点抱住你的时候，你终于哭了。"):
        assert "inference" in grounding.issues(q, reply)
    assert "inference" not in grounding.issues("爸妈也很开心。", "爸妈也替你高兴。")
    assert "repetition" in grounding.issues(
        "最近加班", "感觉这段时间你承受了不少。", grounding.signatures("听起来你真的很不容易。")
    )


def test_same_host_veto_even_with_permissive_callback():
    loop = LearningLoop(CGKContext())
    for i in (1, 2):
        loop.retriever.add(RetrievalResult(f"mock://source/{i}", "mock-local", f"{i} {CLAIM}", CLAIM))
    r = loop.run_learning_cycle(**TASK, evidence_gate=lambda *_: True)
    assert not r["ok"] and "memory_id" not in r and not loop.ctx.skills.active("skill:queue")


def test_route():
    loop, _ = learn()
    graph = loop.ctx.skills
    graph.aliases = {"skill:queue": ("排队规则",)}
    for goal in ("FIFO", "如何实现先进先出？", "queue怎么用", "排队规则"):
        assert graph.relevant(goal)[0].skill_id == "skill:queue"
    assert not graph.relevant("enqueue")
    graph.local_similarity = lambda q, a: 0.93 if "arrival" in a else 0
    assert graph.relevant("先到先服务")
    graph.get("skill:queue").pending_recheck = True
    assert not graph.relevant("先到先服务")


def test_board_revisions(tmp_path):
    log = TaskLedger(tmp_path / "db")
    for at, v in enumerate(("12 V", "5 V")):
        log.remember("board", Fact("U1", "Vin", v, "schematic", at))
    assert log.recall("board", "U1", "Vin", as_of=0).value == "12 V"
    assert not log.recall("other", "U1", "Vin", as_of=1)
    assert TaskLedger(tmp_path / "db").recall("board", "U1", "Vin", as_of=1).value == "5 V"
    log.forget("board", "U1", "Vin")
    assert not log.recall("board", "U1", "Vin", as_of=1)


def test_research_and_coding(tmp_path):
    db = tmp_path / "db"
    log = TaskLedger(db)
    for i in range(4):
        task = Task("repo", "sort", str(i))
        log.record(task, "numeric" if i >= 2 else "lexical", passed=i >= 2, problem=None if i >= 2 else "wrong order")
    assert log.propose("repo", "sort") == ("lexical", "numeric", "wrong order")
    args = ("repo", "sort", "lexical", "numeric")

    def batch(start):
        return [
            (str(n), sorted([str(n), str(n * 10 + 1)]) == [str(n), str(n * 10 + 1)], True)
            for n in range(start, start + 4)
        ]

    with pytest.raises(ValueError):
        log.review(*args, batch(0))

    def paired(start):
        cases = []
        for n in range(start, start + 4):
            values = [str(n), str(n * 10 - 1)]
            expected = [str(n), str(n * 10 - 1)]
            cases.append((str(n), sorted(values) == expected, sorted(values, key=int) == expected))
        return cases

    assert log.review(*args, paired(4)) == "pending"
    with pytest.raises(sqlite3.IntegrityError):
        log.review(*args, paired(4))
    assert TaskLedger(db).review(*args, paired(20)) == "eligible"
    with pytest.raises(ValueError):
        log.review(*args, paired(30))
    log.forget("repo")
    assert not log.propose("repo", "sort")


def test_review_blocks_regression(tmp_path):
    db = TaskLedger(tmp_path / "db")
    assert (
        db.review("papers", "verify", "titles", "abstracts", [(str(i), i == 3, i != 3) for i in range(4)]) == "rejected"
    )


def test_offline_example(tmp_path, monkeypatch):
    from pathlib import Path

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from general_tasks import run

    run(tmp_path / "example.sqlite")
