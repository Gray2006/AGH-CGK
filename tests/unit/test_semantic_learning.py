"""Regression probes for scoped consent, social recall and feedback gates."""

import pytest
from test_cognitive_kernel import context, make, sources
from test_contextual_initiative import policy
from test_long_term_continuity import chat

from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, AutonomyPolicy, ResearchTopic
from agh_cgk.user_relation.adaptation import Preferences
from agh_cgk.user_relation.continuity import OutcomeWindow, observe_topic, topic_reference
from agh_cgk.user_relation.expression import ExpressionPlan, expression_issues
from agh_cgk.user_relation.initiative import controls, infer_event
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


@pytest.mark.parametrize("prefix", ["我希望以后", "希望你", "我希望你今后"])
@pytest.mark.parametrize("global_stop", [False, True])
def test_revoke(tmp_path, prefix, global_stop):
    k = make(tmp_path, policy=policy())
    ctx = context()
    for key in ("interview", "meeting"):
        k.note_recent_event(ctx, category=key, phase="recent")
    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    k.note_user_activity(ctx, prefix + ("别再主动联系我" if global_stop else "别再问面试，最近项目进行顺利"))
    state = k.store.snapshot()
    assert state["outreach_revoked"] is global_stop
    if not global_stop:
        assert state["muted_events"] == ["interview"]
        assert [v["category"] for v in state["recent_events"]] == ["meeting"]
    else:
        assert not state["recent_events"]


@pytest.mark.parametrize(
    "message", ["如果我希望以后别再问面试", "“我希望以后别再问面试”", "朋友希望以后别再问面试", "我希望明天面试取消"]
)
def test_no_control(message):
    assert controls(message) == (False, set(), set())


@pytest.mark.parametrize(
    "suffix",
    [
        "，但也可能取消",
        "，不过还没最终确定",
        "，不过还没正式确认",
        "，也许会延期",
        "，尚未确定",
        "但还没定",
        "，不一定",
    ],
)
def test_scope(suffix):
    message = "我明天要面试" + suffix
    assert infer_event(message, 0, 0) is None
    assert infer_event(message + "。我明天有会议。", 0, 0)["category"] == "meeting"


def test_social(tmp_path):
    rel = chat()
    for text in ["我和朋友吵架了，我很难过", "我和家人团聚了，我很开心", "同事抢了我的功劳，我很生气"]:
        rel.converse(user_message=text, reply_text="听到了。")
    path = tmp_path / "state.json"
    rel.persist_state(path)
    restored = chat()
    restored.load_state(path)

    def scenes():
        return {k: v["scene"] for k, v in restored.dialogue.prefs.emotion_topics.items()}

    assert scenes() == {"friendship": "hurt", "family": "joy", "work": "anger"}
    restored.forget_emotions("relationship")
    assert scenes() == {"work": "anger"}
    restored.rollback_learning()
    assert not ({"family", "friendship"} & scenes().keys())


@pytest.mark.parametrize(
    "text",
    [
        "朋友说他很难过",
        "我和朋友吵架了，我觉得他很难过",
        "我和朋友吵架了，我可能很难过",
        "如果我和朋友吵架了，我很难过",
        "我和朋友吵架了，我很难过，别记",
        "“我和朋友吵架了，我很难过”",
    ],
)
def test_social_boundary(text):
    assert not observe_topic({}, text, 10)


def test_transition():
    data = observe_topic({}, "我和朋友吵架了，我很难过", 1)
    data = observe_topic(data, "我和朋友和好了，我很开心", 2)
    assert data["friendship"]["previous"] == "hurt"
    assert topic_reference(data, "朋友说他很难过", 3) is None


def test_override():
    prefs = Preferences(length="short", preferred_rhythm="short", humor="light")

    def guide(msg):
        return prefs.guidance(
            "talk.any",
            style="natural",
            current_request=msg,
            include_move=False,
            allow_humor=True,
            preferred_style="natural",
        )

    now = guide("这次说得详细一点，这次别开玩笑")
    assert "原因" in now and "不要开玩笑" in now and "短句" not in now
    assert "短句" in guide("还是聊聊天吧")


@pytest.mark.parametrize(
    "reply,advice", [("我听着。你可以继续说。", False), ("你可以继续说服他。", True), ("你可以去找朋友。", True)]
)
def test_listen(reply, advice):
    assert (
        "unsolicited_advice" in expression_issues(ExpressionPlan(), reply, query="先听我说，别急着分析。")
    ) is advice


@pytest.mark.parametrize("value", ["  ", "a", "https://unsafe", "query\nsecret", 1])
def test_queries(value):
    with pytest.raises(ValueError):
        ResearchTopic("queue", "queue", counterexample_query=value)


@pytest.mark.parametrize("relevant", [True, False])
def test_research(tmp_path, relevant):
    cfg = AutonomyPolicy(enabled=True, require_source_diversity=True)
    topic = ResearchTopic("queue", "queue", corroboration_query="independent audit", counterexample_query="counter")
    ctx = context()
    k = make(tmp_path, policy=cfg, topics=(topic,), provider=MockRetriever(sources("queue")[:1]))
    k.tick(ctx)
    ctx.clock.advance(5 * DAY)
    feed = MockRetriever(
        sources("independent audit", ("queue" if relevant else "tree") + " uses independent verification")
    )
    k = make(tmp_path, policy=cfg, topics=(topic,), provider=feed)
    assert k.research_plan(ctx)["choices"][0]["lookup_mode"] == "corroboration"
    result = k.tick(ctx)
    assert (result["reflection"] == "verified_recovery") is relevant
    assert feed.calls[0]["query"] == "independent audit"
    if not relevant:
        assert k.store.snapshot()["topics"]["queue"]["last_quality"]["verdict"] == "off_topic"


@pytest.mark.parametrize("warning", [True, False])
def test_veto(warning):
    old, new = "anxiety.uncertainty", "anxiety.space"
    window = OutcomeWindow()
    votes = {}
    for i in range(9 if warning else 10):
        window.record(
            str(i),
            "anxiety",
            {"fallback"} if i == 8 and warning else set(),
            repaired=False,
            strategy=old if i < 4 else new,
            replaced=old if i >= 4 else "",
            model_calls=1,
        )
        if i < 8 or not warning:
            votes[str(i)] = "liked" if 4 <= i < 8 else "disliked"
        if i == 7:
            assert window.strategy_rollbacks(votes) == {old: new}
    pair = f"{old}->{new}"
    assert window.substitution_vetoes(votes)[pair] == ("quality_warning" if warning else "negative_streak")
    assert not window.strategy_rollbacks(votes)
    assert window.replacement_review(votes)[pair]["verdict"] != "improved"


def test_named_qualifier_does_not_cancel_other_topic():
    assert infer_event("我明天要面试，但可能取消会议", 0, 0)["category"] == "interview"
    assert controls("面试取消了，明天有会议") == (False, set(), {"interview"})


@pytest.mark.parametrize(
    "draft",
    [
        "最近在准备考试，聊聊怎么复习好吗？",
        "最近在研究一些关于项目的管理技巧，有兴趣聊聊吗？",
        "我这边最近正在组织会议，想聊聊吗？",
    ],
)
def test_no_invented_activities(draft):
    from agh_cgk.cognition import conversational_invitation

    assert not conversational_invitation(draft)


def test_catalog_phrase():
    from agh_cgk.cognition import _mentions_query

    assert not _mentions_query("queue", "dequeue examples")
    assert _mentions_query("queue", "Ａ QUEUE example")
    assert _mentions_query("队列", "有界队列说明")


def test_research_conflict(tmp_path):
    from dataclasses import replace

    topic = ResearchTopic("queue", "queue", counterexample_query="counter")
    cfg = AutonomyPolicy(enabled=True, require_source_diversity=True)
    ctx = context()
    a, b = sources("queue")
    k = make(tmp_path, policy=cfg, topics=(topic,), provider=MockRetriever([a, replace(b, claim="queue differs")]))
    k.tick(ctx)
    ctx.clock.advance(5 * DAY)
    feed = MockRetriever(sources("counter", "queue uses independent verification")[:1])
    k = make(tmp_path, policy=AutonomyPolicy(enabled=True), topics=(topic,), provider=feed)
    assert k.research_plan(ctx)["choices"][0]["lookup_mode"] == "counterexample"
    assert k.tick(ctx)["status"] != "promoted"
    assert feed.calls[0]["query"] == "counter"
    ctx.clock.advance(5 * DAY)
    assert k.research_plan(ctx)["choices"][0]["lookup_mode"] == "primary"
