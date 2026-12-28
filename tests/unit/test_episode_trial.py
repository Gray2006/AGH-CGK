import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation.adaptation import Preferences
from agh_cgk.user_relation.continuity import OutcomeWindow, observe_topic, valid_topics
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


def test_two_events(tmp_path):
    rel = chat()
    for msg in ("我和朋友吵架了，我很难过。", "我和朋友和好了，我很开心。", "我和家人团聚了，我很开心。"):
        rel.converse(user_message=msg, reply_text="好。")
    path = tmp_path / "profile.json"
    rel.persist_state(path)
    assert "吵架" not in path.read_text(encoding="utf-8")
    restored = chat()
    restored.load_state(path)
    q = "还记得我之前聊朋友时的感受吗？"
    answer = restored.converse(user_message=q)["text"]
    assert answer.index("吵架") < answer.index("失落") < answer.index("和好") < answer.index("开心")
    assert "家人" not in answer and not restored.ctx.llm.calls
    restored.forget_emotions("relationship")
    restored.rollback_learning()
    assert "吵架" not in restored.converse(user_message=q)["text"]


@pytest.mark.parametrize(
    "msg",
    [
        "如果我和朋友吵架了，我很难过。",
        "朋友说我和朋友吵架了，我很难过。",
        "我和朋友吵架了，我很难过，别记。",
        "我和朋友吵架了，他很难过。",
    ],
)
def test_negative(msg):
    assert not observe_topic({}, msg, 0)


@pytest.mark.parametrize("key", ["episode", "previous_episode"])
@pytest.mark.parametrize("code", ["credit", "private name", {}, None])
def test_invalid(key, code):
    data = observe_topic({}, "我和朋友吵架了，我很难过。", 1)
    data["friendship"][key] = code
    assert not valid_topics(data)


def test_privacy():
    rel = chat()
    rel.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    rel.converse(user_message="我和朋友吵架了，我很难过。", reply_text="好。")
    assert not rel.dialogue.prefs.emotion_topics


def test_preference(tmp_path):
    rel = chat()
    rel.converse(user_message="以后别总夸我。", reply_text="知道了。")
    path = tmp_path / "p.json"
    rel.persist_state(path)
    restored = chat("谢谢你告诉我。", focused_context=True)
    restored.load_state(path)
    restored.converse(user_message="我把报告写完了，很开心。", learn_unknown=False)
    assert "别例行夸奖" in restored.ctx.llm.calls[-1]["system"]
    prefs = restored.dialogue.prefs
    assert "一起庆祝" in prefs.guidance(
        "talk.any", style="natural", include_move=False, current_request="我很开心，这次可以和我一起庆祝。"
    )
    assert prefs.acknowledgment == "specific"
    prefs.observe("以后恢复默认聊天风格。")
    assert prefs.acknowledgment == "auto"


@pytest.mark.parametrize("msg", ["这次别总夸我", "如果以后别总夸我", "朋友说以后别总夸我", "“以后别总夸我”"])
def test_no_learning(msg):
    p = Preferences()
    p.observe(msg)
    assert p.acknowledgment == "auto"


def test_late_feedback():
    old, new = "anxiety.uncertainty", "anxiety.space"
    w = OutcomeWindow()
    votes = {}
    for i in range(12):
        w.record(
            str(i),
            "anxiety",
            set(),
            repaired=False,
            strategy=old if i < 4 else new,
            replaced=old if i >= 4 else "",
            model_calls=1,
        )
        votes[str(i)] = "disliked" if i < 4 or i in (8, 10) else "liked"
    assert w.substitution_vetoes(votes) == {f"{old}->{new}": "gain_lost"}
    votes["10"] = "liked"
    assert not w.substitution_vetoes(votes)


def test_no_stale_episode_after_change():
    data = observe_topic({}, "我和朋友吵架了，我很难过。", 1)
    data = observe_topic(data, "我和朋友见面了，我很开心。", 2)
    assert "episode" not in data["friendship"]
    assert data["friendship"]["previous_episode"] == "argument"


@pytest.mark.parametrize(
    "msg,label",
    [
        ("同事抢了我的功劳，我很生气。", "credit"),
        ("同事支持了我，我很开心。", "support"),
        ("我和家人团聚了，我很开心。", "reunion"),
    ],
)
def test_scoped_activity(msg, label):
    data = observe_topic({}, msg, 0)
    assert next(iter(data.values()))["episode"] == label


def test_episode_logs(monkeypatch):
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "examples"))
    from episode_trial import CASES

    for arm in ("base", "candidate"):
        file = root / "docs" / "evaluation" / f"episode-{arm}.jsonl"
        rows = list(map(json.loads, file.read_text(encoding="utf-8").splitlines()))
        assert len(rows) == 3 * len(CASES)
        for i, row in enumerate(rows):
            session, turn = divmod(i, 3)
            day, a, b = CASES[session]
            assert row["day"] == day and row["input"] == (a, b, "还记得我之前聊朋友时的感受吗？")[turn]
            assert row["reply"].strip() and row["calls"] == (1 if turn < 2 else 0)
            if turn == 2:
                assert ("吵" in row["reply"]) == (arm == "candidate")
                if day and arm == "candidate":
                    assert row["reply"].index("吵架") < row["reply"].index("和好")
