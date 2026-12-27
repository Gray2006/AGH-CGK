"""Regression cases for local event scope, withdrawal and durable facts."""

import pytest
from test_cognitive_kernel import context, make
from test_contextual_initiative import policy

from agh_cgk.user_relation.continuity import observe_topic
from agh_cgk.user_relation.event_memory import observe_outcome
from agh_cgk.user_relation.initiative import controls, infer_event
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


@pytest.mark.parametrize(
    "message",
    [
        "我明天不参加面试了",
        "如果我明天面试会怎样",
        "我明天可能有面试",
        "我明天面试，但还没确定",
        "我明天没有面试",
        "我明天面试吗？",
        "我明天没空参加面试",
        "我明天可能要去面试，最近项目进行顺利",
        "我明天要面试，别记住",
        "I might have an interview tomorrow",
        "I won't attend the interview tomorrow",
        "朋友说我明天要面试",
        "翻译“我明天要面试”",
        "我明天要面试。我的密码是123456",
    ],
)
def test_no_confirmed_event(message):
    assert infer_event(message, 0, 0) is None


@pytest.mark.parametrize(
    "message,mute,closed",
    [
        ("面试取消了，明天有会议", set(), {"interview"}),
        ("别再问面试，最近项目进行顺利", {"interview"}, set()),
        ("我明天不参加面试了，但我明天有会议", set(), {"interview"}),
        ("面试和考试都取消了，不过项目顺利", set(), {"interview", "exam"}),
        ("别再问面试、会议。考试已经结束", {"interview", "meeting"}, {"exam"}),
        ("我希望你别再问面试", {"interview"}, set()),
        ("如果面试取消了，别再问项目", set(), set()),
        ("‘别再问面试’是什么意思？", set(), set()),
        ("面试没有取消，项目可能取消了", set(), set()),
        ("Don't ask about the interview, my project is going well", {"interview"}, set()),
    ],
)
def test_local_control(message, mute, closed):
    assert controls(message) == (False, mute, closed)


def test_private_revocation_survives_restart_without_new_memory(tmp_path):
    k, ctx = make(tmp_path, policy=policy()), context()
    for category in ("interview", "meeting"):
        k.note_recent_event(ctx, category=category, phase="recent")
    before = k.store.snapshot()
    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    k.note_user_activity(ctx, "别再问面试，我明天要考试")
    state = k.store.snapshot()
    assert state["last_user"] == before["last_user"]
    assert [r["category"] for r in state["recent_events"]] == ["meeting"]
    k, ctx = make(tmp_path, policy=policy()), context()
    k.note_user_activity(ctx, "我明天要面试，可以再聊")
    assert k.store.snapshot()["muted_events"] == ["interview"]
    assert k.note_recent_event(ctx, category="interview", phase="recent") is None
    k.set_event_followup("interview", True)
    assert k.note_recent_event(ctx, category="interview", phase="recent")
    assert not ctx.llm.calls


@pytest.mark.parametrize("message", ["我明天可能有面试，我很紧张", "我没参加面试，最近很开心", "我朋友面试，我很开心"])
def test_uncertain_topic_not_promoted(message):
    assert observe_topic({}, message, 1) == {}


def test_inconsistent_outcomes_do_not_refresh_memory():
    prior = observe_outcome({}, "我面试没通过", 1)
    assert prior["interview"]["outcome"] == "failed"
    for message in ("我面试通过了，我面试没通过", "我面试通过了，可能吧", "我面试“这次”通过了"):
        assert observe_outcome(prior, message, 2) == prior


def test_polite_withdrawal_and_reported_speech():
    assert controls("别再问面试好吗？") == (False, {"interview"}, set())
    assert controls("比如，别再问面试") == (False, set(), set())
    assert controls("我不是让你别再问面试") == (False, set(), set())
    assert controls("面试不取消") == (False, set(), set())
    assert controls("面试取消了。我明天可能有会议") == (False, set(), {"interview"})
    assert infer_event("面试取消了，我明天有会议", 0, 0)["category"] == "meeting"
