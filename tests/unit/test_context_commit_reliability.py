"""Regressions across real RelationLayer and CognitiveKernel entry points."""

from contextlib import contextmanager
from dataclasses import replace

import pytest
from test_cognitive_kernel import context, make, sources
from test_contextual_initiative import policy
from test_long_term_continuity import chat

from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.background import SkillStore
from agh_cgk.cognition import CognitiveKernel, CognitiveStore, ResearchTopic
from agh_cgk.events.clock import FakeClock
from agh_cgk.user_relation.adaptation import Preferences, reaction
from agh_cgk.user_relation.continuity import DAY_MS, asks_topic_recall, observe_topic, topic_reference
from agh_cgk.user_relation.emotion import infer_appraisal, infer_user_valence
from agh_cgk.user_relation.event_memory import observe_outcome
from agh_cgk.user_relation.initiative import controls, infer_event
from agh_cgk.user_relation.nuance import calm_correction, read_affect
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

RECALL = "还记得我之前聊面试时的感受吗？"


@pytest.mark.parametrize(
    "message",
    [
        "别再问我还记不记得面试时的感受",
        "你还记得我上次面试的感受吗？然后帮我写封邮件",
        "你还记得我面试时帮我写下的感受吗？",
        "把“还记得我上次面试时的感受吗”翻译成英文",
        "假如你还记得我上次面试的感受",
        "我想了解记得面试时的感受这个说法",
    ],
)
def test_local_recall_never_consumes_other_requests(message):
    assert not asks_topic_recall(message)


def test_compound_recall_includes_older_milestone_but_never_skips_task():
    clock = FakeClock()
    rel = chat("那时你说很紧张。邮件可以从称呼和请假日期开始写。", clock=clock)
    rel.converse(user_message="面试让我很紧张，请长期记住。", reply_text="听到了。", learn_unknown=False)
    clock.advance(40 * DAY_MS)
    result = rel.converse(
        user_message=RECALL + "然后帮我写封邮件。",
        learn_unknown=False,
        retry_repetition=False,
    )
    assert result.get("revision") != "emotion_memory_recall"
    assert result["emotional_memory_reference"]["memory_tier"] == "milestone"
    assert "历史情绪线索" in rel.ctx.llm.calls[0]["prompt"]
    assert "帮我写封邮件" in rel.ctx.llm.calls[0]["prompt"]
    assert result["llm_calls"] == 1


@pytest.mark.parametrize(
    "message",
    [
        "别再提面试时的感受。",
        "我朋友面试很焦虑。",
        "假设我面试失败了。",
        "我准备新一轮面试。",
        "把“面试很紧张”翻译一下。",
    ],
)
def test_ineligible_context_does_not_reinject_emotional_memory(message):
    prior = observe_topic({}, "我面试很紧张。", 1)
    assert topic_reference(prior, message, 2) is None


def test_explicit_calm_supersedes_stale_anxiety_and_survives_restart(tmp_path):
    clock = FakeClock()
    rel = chat(clock=clock)
    rel.converse(user_message="我面试很紧张。", reply_text="听到了。", learn_unknown=False)
    message = "我面试焦虑是之前的事，现在我感觉平静。"
    reading = read_affect(message)
    assert reading.current == ("calm",)
    assert calm_correction(message, reading)
    assert infer_appraisal(message).goal_congruence == 0.5
    assert infer_user_valence(message) == 0
    clock.advance(DAY_MS)
    rel.converse(user_message=message, reply_text="知道了，你现在很平静。", learn_unknown=False)
    state = rel.dialogue.prefs.emotion_topics["interview"]
    assert state["scene"] == "calm" and state["previous"] == "anxiety"
    path = tmp_path / "memory.json"
    rel.persist_state(path)
    restored = chat(clock=clock)
    restored.load_state(path)
    restored.ctx.llm = None
    recalled = restored.converse(user_message=RECALL)
    assert recalled["revision"] == "emotion_memory_recall"
    assert recalled["emotional_memory_recall"]["prior_scene"] == "平静"
    assert recalled["llm_tokens"] == {"in": 0, "out": 0}


def test_local_memory_miss_and_event_recall_work_without_llm():
    rel = chat(remember_outcomes=True)
    rel.ctx.llm = None
    assert rel.converse(user_message=RECALL)["revision"] == "emotion_memory_miss"
    rel.converse(user_message="我面试通过了。", reply_text="好消息。", learn_unknown=False)
    out = rel.converse(user_message="还记得我上次面试结果吗？")
    assert out["event_outcome_recall"]["outcome"] == "通过了"
    assert out["llm_tokens"] == {"in": 0, "out": 0}
    with pytest.raises(RuntimeError, match="converse requires"):
        rel.converse(user_message="请帮我写一个新的方案。")


def test_historical_emotion_not_refreshed_by_a_nonaffirmative_present_state():
    prior = observe_topic({}, "我面试很紧张。", 1)
    assert observe_topic(prior, "我面试焦虑是之前的事，现在已经不紧张了。", 2) == prior
    assert observe_topic({}, "面试睡不着。", 1) == {}  # no first person
    assert observe_topic({}, "我面试睡不着。", 1)["interview"]["scene"] == "anxiety"


@pytest.mark.parametrize(
    "message",
    [
        "假如我以后希望你简短一点。",
        "我同事说以后你应该简短一点。",
        "我朋友希望你以后温柔一点。",
        "例如我以后希望你少开玩笑。",
    ],
)
def test_examples_and_third_party_cannot_teach_durable_preference(message):
    prefs = Preferences()
    prefs.observe(message)
    assert prefs == Preferences()
    assert reaction("我同事说你理解错了。") is None


def test_last_clear_humor_preference_applies():
    prefs = Preferences()
    prefs.observe("以后别开玩笑，不过偶尔可以开玩笑。")
    assert prefs.humor == "light"
    prefs.observe("以后可以开玩笑，但别开玩笑。")
    assert prefs.humor == "off"


@pytest.mark.parametrize(
    "message",
    [
        "我本以为面试通过了。",
        "我面试通过了，我面试没通过。",
        "我上次面试通过了。",
        "我面试通过了，不过后来通知说错了。",
    ],
)
def test_false_new_events_do_not_schedule_proactive_chat(message):
    assert infer_event(message, 1, 0) is None


def test_explicit_retraction_clears_only_target_and_disables_scheduled_followup(tmp_path):
    k, ctx = make(tmp_path, policy=policy()), context()
    rel = chat(remember_outcomes=True)
    # Schedule and later withdraw a specific event; unrelated meeting remains.
    k.note_user_activity(ctx, "我今天面试通过了。")
    k.note_recent_event(ctx, category="meeting", phase="upcoming")
    message = "我面试通过了，不过后来通知说错了。"
    assert controls(message) == (False, set(), {"interview"})
    k.note_user_activity(ctx, message)
    assert [row["category"] for row in k.store.snapshot()["recent_events"]] == ["meeting"]
    rel.converse(user_message="我面试通过了。", reply_text="好。", learn_unknown=False)
    rel.converse(user_message="我考试通过了。", reply_text="好。", learn_unknown=False)
    rel.converse(user_message=message, reply_text="那先不判断面试结果。", learn_unknown=False)
    assert set(rel.dialogue.prefs.event_outcomes) == {"exam"}
    assert all("interview" not in c["prefs"].get("event_outcomes", {}) for c in rel.dialogue.checkpoints)
    assert rel.rollback_learning()
    assert "interview" not in rel.dialogue.prefs.event_outcomes
    rel.ctx.llm = None
    assert rel.converse(user_message="还记得我上次面试结果吗？")["revision"] == "event_outcome_miss"


@pytest.mark.parametrize(
    "text",
    [
        "我面试时说错了一个词。",
        "假如我的面试通知说错了。",
        "我面试通知没有说错。",
        "我朋友的面试通知说错了。",
    ],
)
def test_unrelated_or_hypothetical_error_does_not_retract_outcome(text):
    prior = observe_outcome({}, "我面试通过了。", 1)
    assert observe_outcome(prior, text, 2) == prior
    assert controls(text)[2] == set()


def test_pause_at_skill_commit_boundary_blocks_promotion(tmp_path, monkeypatch):
    k, ctx = make(tmp_path), context()
    original = k.skill_store.transaction

    @contextmanager
    def pause_before_lock():
        k.pause()
        with original() as db:
            yield db

    monkeypatch.setattr(k.skill_store, "transaction", pause_before_lock)
    result = k.tick(ctx)
    assert result["status"] == "revoked_before_commit"
    assert not k.skill_store.active_keys()
    assert k.research_audits()[0]["status"] == "revoked_before_commit"


def test_host_privacy_change_during_retrieval_blocks_promotion(tmp_path):
    ctx = context()

    class PrivacySwitch(MockRetriever):
        def search(self, *args, **kwargs):
            result = super().search(*args, **kwargs)
            ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
            return result

    k = make(tmp_path, provider=PrivacySwitch(sources("queue")))
    assert k.tick(ctx)["status"] == "revoked_before_commit"
    assert not k.skill_store.active_keys()


def test_tightened_diversity_gate_is_rechecked_before_commit(tmp_path, monkeypatch):
    rows = sources("queue")
    rows[1] = replace(rows[1], source_uri="local://first/other")
    k = make(tmp_path, provider=MockRetriever(rows))
    k.policy = replace(k.policy, require_source_diversity=False)
    original = k.skill_store.transaction

    @contextmanager
    def tighten_before_lock():
        k.policy = replace(k.policy, require_source_diversity=True)
        with original() as db:
            yield db

    monkeypatch.setattr(k.skill_store, "transaction", tighten_before_lock)
    assert k.tick(context())["status"] == "revoked_before_commit"
    assert not k.skill_store.active_keys()


def test_shared_sqlite_file_commits_without_nested_writer_lock(tmp_path):
    path = tmp_path / "shared.sqlite"
    k = CognitiveKernel(
        CognitiveStore(path),
        SkillStore(path),
        (ResearchTopic("queue", "queue"),),
        MockRetriever(sources("queue")),
        replay=lambda c: "verification" in c.artifact,
        contract=lambda _: True,
        policy=policy(research_daily=1),
    )
    assert k.tick(context())["status"] == "promoted"
    assert k.skill_store.active_keys() == {"skill:queue"}
