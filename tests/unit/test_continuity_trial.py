from dataclasses import replace

import pytest
from test_cognitive_kernel import context, make, sources
from test_contextual_initiative import policy
from test_long_term_continuity import chat

from agh_cgk.cognition import HOUR, _paused, research_quality
from agh_cgk.user_relation.adaptation import DialogueMemory, practice_target
from agh_cgk.user_relation.continuity import OutcomeWindow
from agh_cgk.user_relation.nuance import trim_celebration


@pytest.mark.parametrize("word", ["紧张", "担心", "委屈", "期待"])
def test_restart(tmp_path, word):
    first = chat()
    for message in (f"我面试很{word}。", "我面试焦虑是之前的事，现在我感觉平静。"):
        first.converse(user_message=message, reply_text="好。")
    path = tmp_path / "profile.json"
    first.persist_state(path)
    rel = chat()
    rel.load_state(path)
    q = "还记得我之前聊面试时的感受吗？"
    answer = rel.converse(user_message=q)["text"]
    assert answer.index(word) < answer.index("平静") and "你现在" not in answer and "不代表" not in answer
    if word == "紧张":
        assert answer == "记得。刚聊到面试时，你说自己有些紧张，后来又说已经平静下来了。"
    assert rel.converse(user_message=q)["text"] != answer
    rel.forget_emotions("interview")
    assert not rel.dialogue.history and not rel.ctx.llm.calls


@pytest.mark.parametrize("target", ["面试", "考试", "演讲", "复试"])
def test_target(target):
    memory = DialogueMemory(history=[("我准备" + target + "很紧张，地点在北楼。", "旧建议")])
    query = "这次说得详细一点，帮我安排练习。"
    prompt = memory.prompt(query, [], focused=True)
    assert target in prompt and "北楼" not in prompt and "旧建议" not in prompt
    assert memory.prompt(query, [], focused=True, include_history=False) == query


@pytest.mark.parametrize("previous", ["如果我面试", "我朋友要面试", "我要面试和演讲", "我取消面试了", "我可能要面试"])
def test_no_guess(previous):
    assert not practice_target("帮我安排练习", previous)


def test_opening(tmp_path):
    rel = chat("太好了！你们终于能一起吃饭了。", focused_context=True, longitudinal_feedback=True)
    rel.converse(user_message="我和家人团聚了，我很开心。", learn_unknown=False)
    path = tmp_path / "p.json"
    rel.persist_state(path)
    restored = chat("太好了！你们又能一块儿聊天了。", focused_context=True, longitudinal_feedback=True)
    restored.load_state(path)
    out = restored.converse(user_message="我和朋友和好了，我很开心。", learn_unknown=False)
    assert out["text"] == "你们又能一块儿聊天了。" and out["llm_calls"] == 1


@pytest.mark.parametrize("text", ["太好了！", "太好了，但你还有顾虑。", "“太好了！欢迎你回来。”", "太好了！好啊。"])
def test_no_blind_trim(text):
    assert trim_celebration(text) == text


@pytest.mark.parametrize(
    "body,send",
    [
        ("面试这个话题，有兴趣交流一下吗？", True),
        ("想听听你对面试的看法。", True),
        ("我最近在研究面试，有兴趣交流吗？", False),
        ("面试想聊聊吗？想聊聊吗？", False),
        ("面试，想交流交流交流吗？", False),
        ("想聊聊面试吗？必须回复。", False),
    ],
)
def test_invitation(tmp_path, body, send):
    delivered = []
    ctx = context(body)
    k = make(
        tmp_path,
        policy=policy(conversational_outreach=True, affect_outreach=False),
        send=lambda _, text: delivered.append(text) or True,
    )
    k.note_user_activity(ctx)
    k.note_recent_event(ctx, category="interview", phase="recent")
    ctx.clock.advance(3 * HOUR)
    assert (k.tick(ctx)["status"] == "sent") is send
    assert delivered == ([body] if send else []) and len(ctx.llm.calls) == 1


def test_mirrors():
    a, b = sources("queue")
    report = " ".join(f"queue observation {i} independent measurements" for i in range(12))
    assert (
        research_quality([replace(a, content=report), replace(b, content=report + " syndicated")])["verdict"]
        == "duplicate_text"
    )
    history = [["corroboration", False], ["primary", False], ["corroboration", False]]
    assert _paused({"lookup_checks": history}) == ["corroboration"]
    history.extend([["primary", False]] * 2)
    assert not _paused({"lookup_checks": history})


@pytest.mark.parametrize("last,expected", [("liked", "repeated_gain"), ("corrected", "gain_lost")])
def test_replication(last, expected):
    old, new = "anxiety.uncertainty", "anxiety.space"
    ledger = OutcomeWindow()
    votes = {}
    for i in range(12):
        ledger.record(
            str(i),
            "anxiety",
            set(),
            repaired=False,
            strategy=old if i < 4 else new,
            replaced=old if i >= 4 else "",
            model_calls=1,
        )
        votes[str(i)] = "liked" if 4 <= i < 8 else "disliked" if i < 4 else last
    pair = f"{old}->{new}"
    assert ledger.replacement_review(votes)[pair]["replication"]["verdict"] == expected
    del votes["7"]
    assert "replication" not in ledger.replacement_review(votes)[pair]


def test_loop():
    rel = chat("保持自信，保持自信，保持自信，保持自信。", longitudinal_feedback=True)
    out = rel.converse(user_message="我面试很紧张。", learn_unknown=False)
    assert "decoding_loop" in out["expression_warnings"]
    rel.feedback(out["response_id"], "liked")
    assert not rel.dialogue.prefs.expression_scores


def test_archived_comparison(monkeypatch):
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "examples"))
    from check_continuity_trial import compare

    results = compare()
    for name, row in results.items():
        small = "14b" in name
        candidate = name.startswith("continuity") and name.endswith("candidate")
        assert row["hits"] == (10 if small else 14)
        assert row["calls"] == 3 * row["hits"]
        assert row["disclaimers"] == (0 if candidate else row["hits"])
        assert row["interview"] is candidate
        if small:
            assert (row["opener"], row["captured"]) == ((2, 7) if candidate else (5, 3))
        else:
            assert row["correction"] and row["speech"] is candidate and row["captured"] == 0
    base, new = map(
        json.loads, (root / "docs/evaluation/practice-budget.jsonl").read_text(encoding="utf-8").splitlines()
    )
    assert base["system"] == new["system"] and "面试" in new["reply"]
