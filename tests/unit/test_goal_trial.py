import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation import goals, validation
from agh_cgk.user_relation.continuity import OutcomeWindow
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

PLAN = "我打算和朋友一起学陶艺，因为想放松。"
WHY = "还记得我为什么想学陶艺吗？"


def test_goal_restore(tmp_path):
    r = chat(goal_memory=True)
    r.converse(user_message=PLAN, reply_text="好。")
    path = tmp_path / "state.json"
    r.persist_state(path)
    assert "学陶艺" not in path.read_text(encoding="utf-8")
    r = chat(goal_memory=True)
    r.load_state(path)
    r.ctx.llm = None
    assert "放松" in r.converse(user_message=WHY)["text"]
    r.converse(user_message="更正一下，我打算和家人一起学陶艺，因为想陪家人。", reply_text="好。")
    assert "陪家人" in r.converse(user_message=WHY)["text"]
    r.forget_goal("学陶艺")
    assert not r.dialogue.prefs.goal_links
    assert all(not c["prefs"]["goal_links"] for c in r.dialogue.checkpoints)


@pytest.mark.parametrize(
    "msg",
    [
        "我打算明天不去",
        "我准备面试很紧张",
        "我打算和谁一起学陶艺",
        "我打算和小明一起学陶艺。",
        "如果我打算学陶艺",
        "我可能计划学陶艺",
        "我已经开始学陶艺了。",
    ],
)
def test_abstain(msg):
    assert not goals.observe({}, msg, 0)


def test_boundaries():
    for private in (True, False):
        r = chat(goal_memory=private)
        if private:
            r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
        r.converse(user_message=PLAN, reply_text="好。")
        assert not r.dialogue.prefs.goal_links
    data = goals.observe({}, PLAN, 0)
    assert data and goals.valid(data)
    assert goals.answer(data, WHY, 91 * goals.DAY) is None
    assert goals.observe(data, PLAN.replace("朋友", "同学"), 1) == data
    next(iter(data.values()))["role"] = "小明"
    assert not goals.valid(data)


def trial(n):
    w = OutcomeWindow()
    votes = {}
    for i in range(n):
        style = "natural" if i % 2 == 0 else "concise"
        w.record(str(i), "anxiety", set(), repaired=False, strategy="anxiety.space", style=style, model_calls=1)
        votes[str(i)] = "liked" if i % 2 else "disliked"
    return w, votes


def test_disjoint():
    w, v = trial(16)

    def status():
        return validation.evaluate(w.rows, v)["anxiety"]["status"]

    assert status() == "validated"
    v["8"] = v["10"] = v["12"] = "liked"
    assert status() == "rejected"
    v["13"] = v["15"] = "disliked"
    assert status() == "paused"
    w, v = trial(15)
    assert status() == "pending"
    v.clear()
    assert not validation.evaluate(w.rows, v)


def test_apply():
    r = chat("先把最担心的一点说出来。", focused_context=True, longitudinal_feedback=True, verified_style=True)
    w, v = trial(16)
    r.dialogue.outcomes = w
    r.dialogue.rated = v
    r.dialogue.expression_moves = dict.fromkeys(v, "anxiety.space")
    r.dialogue.moves = dict.fromkeys(v, "listen.detail")
    out = r.converse(user_message="我很紧张。", learn_unknown=False)
    assert out["expression_plan"]["style"] == "concise"


def test_cross_session_correction_and_forget(tmp_path):
    from agh_cgk.events.clock import FakeClock

    path = tmp_path / "profile.json"
    for day, text in [
        (0, PLAN),
        (12, "更正一下，我打算和家人一起学陶艺，因为想陪家人。"),
        (40, "我准备和同事一起做播客，因为想练习表达。"),
    ]:
        r = chat(goal_memory=True, clock=FakeClock(day * goals.DAY))
        if day:
            r.load_state(path)
        r.converse(user_message=text, reply_text="明白。")
        r.persist_state(path)
    r.ctx.llm = None
    replies = [r.converse(user_message=WHY)["text"] for _ in range(2)]
    assert len(set(replies)) == 2
    assert all("陪家人" in t and "放松" not in t for t in replies)
    r.forget_goal("学陶艺")
    assert goals.key("做播客") in r.dialogue.prefs.goal_links
    while r.rollback_learning():
        assert goals.key("学陶艺") not in r.dialogue.prefs.goal_links


def test_guard_inferred_style_and_explicit_override():
    r = chat("慢慢说。", "慢慢来。", focused_context=True, longitudinal_feedback=True, verified_style=True)
    r.dialogue.prefs.style_scores["anxiety.concise"] = 4
    assert r.converse(user_message="我很紧张。", learn_unknown=False)["expression_plan"]["style"] == "natural"
    r.dialogue.prefs.style_by_scene["anxiety"] = "gentle"
    w, v = trial(16)
    r.dialogue.outcomes = w
    r.dialogue.rated = v
    r.dialogue.expression_moves = dict.fromkeys(v, "anxiety.space")
    r.dialogue.moves = dict.fromkeys(v, "listen.detail")
    assert r.converse(user_message="我很紧张。", learn_unknown=False)["expression_plan"]["style"] == "gentle"


def test_spurious_turn():
    from agh_cgk.user_relation.open_memory import polish

    text = "先把泥揉匀。\n\n用户: 下一步呢？"
    assert polish(text, "怎么做陶艺？", False, []) == "先把泥揉匀。"
    assert polish(text, "写一段对话", False, []) == text


def test_model_warning_stops_promotion():
    w, v = trial(16)
    w.record(
        "warning", "anxiety", {"semantic"}, repaired=False, strategy="anxiety.space", style="concise", model_calls=1
    )
    assert validation.evaluate(w.rows, v)["anxiety"]["status"] == "paused"


@pytest.mark.parametrize("size", ["14b", "16b"])
def test_goal_trial_evidence(size):
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "docs" / "evaluation"

    def read(group):
        path = root / f"goal-{size}-{group}.jsonl"
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]

    base, candidate = read("base"), read("candidate")
    assert len(candidate) == len(base) == 12
    assert [(r["day"], r["query"]) for r in base] == [(r["day"], r["query"]) for r in candidate]
    assert [r["day"] for r in candidate[1::2]] == [0, 5, 12, 22, 40, 65]
    for row, value in zip(candidate[1::2], ("放松", "同事", "家人", "开始", "陪家人", "搁"), strict=True):
        assert row["calls"] == 0 and value in row["reply"]
    assert "放松" not in candidate[9]["reply"]


def test_capacity_and_eviction():
    data = {}
    for i in range(17):
        data = goals.observe(data, "我打算学" + chr(65 + i), i)
    assert len(data) == 16 and goals.key("学A") not in data
    assert goals.valid(data)


def test_no_unattributed_holdout():
    w, v = trial(16)
    for row in list(w.rows.values())[8:]:
        row["model_calls"] = 0
    result = validation.evaluate(w.rows, v)["anxiety"]
    assert result["status"] == "pending"
    assert result["validation_samples"] == [0, 0]


def test_decode_loop():
    from agh_cgk.user_relation.open_memory import polish

    for suffix in ["用户，你好！", "慢慢来。"]:
        text = "先说最担心的事。\n\n" + suffix + "\n\n" + suffix
        result = polish(text, "明天要上台，我有点紧张。", False, [])
        assert result.count(suffix) == (0 if "用户" in suffix else 1)
        assert polish(text, "原样复述", False, []) == text


def test_partial_third_copy():
    from agh_cgk.user_relation.open_memory import trim_decode_loop

    first = "你紧张的心情，我们理解。你正在经历一个适应和过渡期，这是很常见的。"
    tail = "你正在经历一个适应和过渡期，这很常见，我们理解。你正在经历一个适应和过渡期，这很"
    assert trim_decode_loop(first + tail) == first
    changed = first + tail.replace("常见", "不常见")
    assert trim_decode_loop(changed) == changed
    answer = "可以先说第一句。"
    comment = "这个回答简洁有力，它表达了用户对于回答的期待。"
    assert trim_decode_loop(answer + comment * 2 + comment[:12]) == answer
