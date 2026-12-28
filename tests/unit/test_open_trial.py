import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation.open_memory import DAY, lookup, observe, polish, valid
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

SAVE = "请记住，修复老收音机又叫旧物修复，让我很开心。"
ASK = "还记得我做旧物修复时的心情吗？"


def test_open_restore(tmp_path):
    r = chat(open_memory=True)
    r.converse(user_message=SAVE, reply_text="好。")
    path = tmp_path / "profile"
    r.persist_state(path)
    assert "收音机" not in path.read_text(encoding="utf-8")
    s = chat(open_memory=True)
    s.load_state(path)
    s.ctx.llm = None
    assert "开心" in s.converse(user_message=ASK)["text"]
    s.converse(user_message="请记住，旧物修复，让我很平静。", reply_text="好。")
    answer = s.converse(user_message="还记得我修复老收音机时的感受吗？")["text"]
    assert answer.index("开心") < answer.index("平静")
    s.forget_named_event("旧物修复")
    s.rollback_learning()
    assert not s.dialogue.prefs.named_events


@pytest.mark.parametrize(
    "msg",
    [
        SAVE[4:],
        "如果" + SAVE,
        "请记住，密码让我很开心。",
        "请记住，朋友修电脑，让我很开心。",
        "请记住，账号又叫别名，让我很开心。",
        SAVE + "不要保存。",
        "请记住，我可能毕业了，我很开心。",
    ],
)
def test_ignore(msg):
    assert not observe({}, msg, 1)


def test_isolation():
    data = observe({}, SAVE, 1)
    assert valid(data)
    assert lookup(data, ASK, 90 * DAY)
    assert not lookup(data, ASK, 91 * DAY)
    assert not lookup(data, ASK + "再帮我写封信", 10)
    assert not lookup(data, ASK, 0)
    assert observe(data, "请记住，拼图又叫旧物修复，让我很生气。", 2) == data
    assert not valid({"free text": next(iter(data.values()))})


@pytest.mark.parametrize("args", [{}, {"open_memory": True, "remember_emotions": False}, {"open_memory": True}])
def test_privacy(args):
    r = chat(**args)
    if len(args) == 1:
        r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    r.converse(user_message=SAVE, reply_text="好。")
    assert not r.dialogue.prefs.named_events


def test_new_label():
    data = observe({}, "请记住，我终于学会拉花了，我很自豪。", 1)
    assert lookup(data, "你还记得我学会拉花那天的感受吗？", 3)["prior_scene"] == "自豪"


def test_different_across_restores(tmp_path):
    path = tmp_path / "p"
    r = chat(longitudinal_feedback=True)
    for msg in ("我和朋友吵架了，我很难过。", "我和朋友和好了，我很开心。"):
        r.converse(user_message=msg, reply_text="好。")
    answers = []
    for _ in range(3):
        r.persist_state(path)
        r = chat(longitudinal_feedback=True)
        r.load_state(path)
        answer = r.converse(user_message="还记得我之前聊朋友时的感受吗？")["text"]
        assert answer.index("吵架") < answer.index("和好")
        answers.append(answer)
    assert len(set(answers)) == 3
    r.forget_emotions()
    assert not r.dialogue.recall_signatures


@pytest.mark.parametrize("prefix", ["太好了！", "那真是太好了，", "作为一个AI助手，"])
def test_openers(prefix):
    body = "你把报告里最难的部分写完了。"
    assert polish(prefix + body + "以上仅供参考。", "我写完了", True, []) == body
    assert polish(prefix + body, "请原样引用", True, []) == prefix + body


def test_repeat():
    assert (
        polish("听起来，你已经想清楚下一步了。", "继续", False, [("问题", "听起来，你很在意。")])
        == "你已经想清楚下一步了。"
    )


def test_new_frame():
    from agh_cgk.user_relation.open_memory import repeated_frame

    hint = repeated_frame([("a", "风过松林，第一件事。"), ("b", "风过松林，另一件事。")])
    assert "开头" in hint and "松林" not in hint
    assert "结尾" in repeated_frame([("a", "换句话说，随时找我。"), ("b", "慢慢看，随时找我。")])


def test_short_praise():
    text = "那真是太好了，辛苦你了。"
    assert polish(text, "写完了", True, []) == "辛苦你了。"
    assert polish(text, "写完了", False, []) == text
    assert polish("太好了！", "完成了", True, []) == "太好了！"


def test_open_archives():
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2] / "docs" / "evaluation"

    def records(name):
        return list(map(json.loads, (root / (name + ".jsonl")).read_text(encoding="utf-8").splitlines()))

    for baseline, candidate in [("episode-candidate", "open-14b-final"), ("open-16b-base", "open-16b-candidate")]:
        before, after = records(baseline), records(candidate)
        assert [(r["day"], r["input"]) for r in before] == [(r["day"], r["input"]) for r in after]

        def recalls(rows):
            return [r["reply"] for r in rows if "聊朋友时" in r["input"] and r["day"]]

        assert len(set(recalls(before))) == 1
        assert len(set(recalls(after))) == 3
        assert all(r.index("吵架") < r.index("和好") for r in recalls(after))
        if "16b" in candidate:
            assert len(after) == 15 and sum(r["calls"] for r in after) == 9
            for i in (7, 11):
                assert "开心" in after[i]["reply"] and after[i]["calls"] == 0
        else:
            assert len(after) == 12 and sum(r["calls"] for r in after) == 8
