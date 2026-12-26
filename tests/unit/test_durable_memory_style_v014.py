"""Hierarchical memory and feedback-driven style are local, finite and reversible."""

import json

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.adaptation import DialogueMemory, Preferences
from agh_cgk.user_relation.continuity import DAY_MS, MILESTONE_TTL_MS, OutcomeWindow
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy
from agh_cgk.user_relation.semantic import durable_motif_repeat, generic_motif


class Script(MockLLM):
    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, system=None, max_tokens=64):
        super().complete(prompt, system=system, max_tokens=max_tokens)
        return next(self.answers, "我能理解你的感受。")


def make(clock, *answers, **kwargs):
    return RelationLayer(
        CGKContext(
            clock=clock,
            llm=Script(*answers),
            budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10),
        ),
        **kwargs,
    )


def say(rel, query):
    return rel.converse(user_message=query, reply_text="知道了。", learn_unknown=False)


RECALL = "还记得我之前聊面试时的感受吗？"


def test_explicit_milestone_survives_30_days_and_restart(tmp_path):
    clock = FakeClock()
    rel = make(clock)
    say(rel, "面试失败我很失落，这件事对我很重要。")
    assert rel.dialogue.prefs.emotion_milestones["interview"]["scene"] == "hurt"
    clock.advance(40 * DAY_MS)
    path = tmp_path / "profile.json"
    rel.persist_state(path)
    assert "面试失败我很失落" not in path.read_text(encoding="utf-8")
    restored = make(clock)
    restored.load_state(path)
    result = restored.converse(user_message=RECALL)
    assert result["emotional_memory_recall"]["memory_tier"] == "milestone"
    assert "较早" in result["text"] and "近期没有" in result["text"]
    assert not restored.ctx.llm.calls


def test_separated_evidence_consolidates_but_same_day_does_not():
    clock = FakeClock()
    rel = make(clock)
    say(rel, "面试让我很焦虑。")
    say(rel, "面试让我很担心。")
    assert not rel.dialogue.prefs.emotion_milestones
    clock.advance(DAY_MS)
    say(rel, "这次面试让我很开心。")
    record = rel.dialogue.prefs.emotion_milestones["interview"]
    assert record["previous"] == "anxiety" and record["scene"] == "joy"


def test_milestone_read_does_not_refresh_and_expires():
    clock = FakeClock()
    rel = make(clock)
    say(rel, "面试让我很紧张，请长期记住。")
    timestamp = rel.dialogue.prefs.emotion_milestones["interview"]["last_ms"]
    clock.advance(60 * DAY_MS)
    assert rel.converse(user_message=RECALL)["revision"] == "emotion_memory_recall"
    assert rel.dialogue.prefs.emotion_milestones["interview"]["last_ms"] == timestamp
    clock.advance(MILESTONE_TTL_MS - 60 * DAY_MS + 1)
    assert rel.converse(user_message=RECALL)["revision"] == "emotion_memory_miss"
    assert not rel.dialogue.prefs.emotion_milestones


@pytest.mark.parametrize(
    "query",
    [
        "假如我面试很焦虑，这件事对我很重要。",
        "如果我面试很焦虑，请长期记住。",
        "我朋友面试很焦虑，我帮他问，请长期记住。",
        "我面试很焦虑，密码123456，请长期记住。",
    ],
)
def test_ineligible_source_never_becomes_milestone(query):
    rel = make(FakeClock())
    say(rel, query)
    assert not rel.dialogue.prefs.emotion_milestones


def test_selective_forget_removes_both_tiers_and_rollback(tmp_path):
    clock = FakeClock()
    rel = make(clock)
    say(rel, "面试让我很焦虑，请长期记住。")
    say(rel, "我工作很开心，这件事对我很重要。")
    assert rel.forget_emotions("interview")
    assert list(rel.dialogue.prefs.emotion_milestones) == ["work"]
    assert "interview" not in rel.dialogue.prefs.emotion_topics
    assert all(
        "interview" not in c["prefs"].get(key, {})
        for c in rel.dialogue.checkpoints
        for key in ("emotion_topics", "emotion_milestones")
    )
    assert rel.rollback_learning()
    assert "interview" not in rel.dialogue.prefs.emotion_milestones
    assert rel.converse(user_message=RECALL)["revision"] == "emotion_memory_miss"
    with pytest.raises(ValueError):
        rel.forget_emotions("invented")


def test_archive_ignored_for_unrelated_and_private_context():
    clock = FakeClock()
    rel = make(clock, "先聊聊这次吧。")
    say(rel, "我面试很焦虑，这件事对我很重要。")
    clock.advance(50 * DAY_MS)
    out = rel.converse(user_message="面试让我很开心。", learn_unknown=False)
    assert out["emotional_memory_reference"] is None
    rel.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    say(rel, "我考试好焦虑，这件事对我很重要。")
    assert "study" not in rel.dialogue.prefs.emotion_milestones


def test_old_profile_migrates_and_malformed_milestones_rejected():
    raw = DialogueMemory().export()
    del raw["prefs"]["emotion_milestones"]
    assert not DialogueMemory.restore(raw).prefs.emotion_milestones
    raw["prefs"]["emotion_milestones"] = {"raw transcript": {"scene": "joy"}}
    with pytest.raises(ValueError):
        DialogueMemory.restore(raw)


def test_feedback_transfer_requires_two_related_scenes_and_veto():
    prefs = Preferences()
    prefs.adjust_style("hurt", "gentle", 2)
    assert prefs.contextual_style("anxiety") == "natural"
    prefs.adjust_style("fatigue", "gentle", 2)
    assert prefs.contextual_style("anxiety") == "gentle"
    assert prefs.contextual_style("joy") == "natural"
    prefs.adjust_style("anxiety", "gentle", -1)
    assert prefs.contextual_style("anxiety") == "natural"
    prefs.style_by_scene["anxiety"] = "listening"
    assert prefs.contextual_style("anxiety") == "listening"


def test_conditional_style_correction_not_global():
    prefs = Preferences(direct=True)
    prefs.observe("以后我焦虑时温柔一点。")
    assert "省去安慰式" not in prefs.guidance("listen.detail", style="normal", preferred_style="gentle")
    prefs.observe("以后我焦虑时不要太温柔。")
    assert prefs.contextual_style("anxiety") == "natural"
    assert prefs.direct
    prefs.observe("以后我焦虑时先听我说，但是改成简短一点。")
    assert prefs.contextual_style("anxiety") == "concise"


def test_motif_no_raw_record_and_repeat_after_restart(tmp_path):
    clock = FakeClock()
    rel = make(clock, "我理解你的感受。", "我懂你的心情。", optional_revision_limit=0)
    rel.converse(user_message="我很焦虑。", learn_unknown=False)
    rel.converse(user_message="我很委屈。", learn_unknown=False)
    path = tmp_path / "profile.json"
    rel.persist_state(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    rows = saved["dialogue"]["outcomes"]
    assert [r["motif"] for r in rows.values()] == ["validation", "validation"]
    assert "我理解你的感受" not in path.read_text(encoding="utf-8")
    resumed = make(clock, "我能理解你的感受。", optional_revision_limit=0)
    resumed.load_state(path)
    result = resumed.converse(user_message="我还是很难过。", learn_unknown=False)
    assert result["semantic_repetition"]["detected_draft"]
    assert result["llm_calls"] == 1
    assert not durable_motif_repeat("我理解你的感受，你的报告被否定确实不好受。", ["validation"] * 4)


def test_outcome_old_motif_and_direct_credit_validation():
    window = OutcomeWindow()
    window.record("r", "hurt", set(), repaired=False, style="direct")
    assert window.rows["r"]["style"] == "plain"
    raw = window.rows
    del raw["r"]["motif"]
    assert OutcomeWindow.restore(raw).rows["r"]["motif"] == ""
    raw["r"]["motif"] = "raw conversation"
    with pytest.raises(ValueError):
        OutcomeWindow.restore(raw)
    assert generic_motif("我理解你的感受。") == "validation"
    assert not generic_motif("我理解你的感受。那次面试确实不顺利。")


def test_opt_in_event_outcome_memory_recalls_fact_not_emotion(tmp_path):
    clock = FakeClock()
    rel = make(clock, remember_outcomes=True)
    say(rel, "我上次面试没通过，很失落。")
    clock.advance(40 * DAY_MS)
    path = tmp_path / "outcome.json"
    rel.persist_state(path)
    resumed = make(clock, remember_outcomes=True)
    resumed.load_state(path)
    out = resumed.converse(user_message="还记得我上次面试结果吗？")
    assert out["revision"] == "event_outcome_recall"
    assert out["event_outcome_recall"]["outcome"] == "没有通过"
    assert not resumed.ctx.llm.calls
    assert "我上次面试没通过" not in path.read_text(encoding="utf-8")
    say(resumed, "我这次面试通过了。")
    assert resumed.converse(user_message="你还记得我之前面试的结果吗？")["event_outcome_recall"]["outcome"] == "通过了"
    clock.advance(MILESTONE_TTL_MS + 1)
    assert resumed.converse(user_message="还记得我上次面试结果吗？")["revision"] == "event_outcome_miss"


@pytest.mark.parametrize(
    "query",
    [
        "我朋友面试通过了。",
        "我面试可能通过了。",
        "假设我面试通过了。",
        "我面试通过了吗？",
        "“我面试通过了。”",
        "我面试通过了，账号123456。",
        "我面试没通过，但是后来通过了。",
    ],
)
def test_outcome_admission_is_strict(query):
    rel = make(FakeClock(), remember_outcomes=True)
    say(rel, query)
    assert not rel.dialogue.prefs.event_outcomes


def test_outcomes_opt_out_privacy_and_deletion_across_rollback():
    rel = make(FakeClock())
    say(rel, "我面试通过了。")
    assert not rel.dialogue.prefs.event_outcomes
    rel.remember_outcomes = True
    say(rel, "我面试通过了。")
    say(rel, "我考试没通过。")
    assert set(rel.dialogue.prefs.event_outcomes) == {"interview", "exam"}
    rel.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    say(rel, "我完成了项目。")
    assert "project" not in rel.dialogue.prefs.event_outcomes
    assert rel.forget_event_outcomes("interview")
    assert "interview" not in rel.dialogue.prefs.event_outcomes
    assert all("interview" not in c["prefs"].get("event_outcomes", {}) for c in rel.dialogue.checkpoints)
    rel.ctx.privacy = PrivacyPolicy(AuditMode.BALANCED)
    assert rel.rollback_learning()
    assert "interview" not in rel.dialogue.prefs.event_outcomes


def test_explicit_emotion_erasure_is_available_during_privacy_only():
    rel = make(FakeClock())
    say(rel, "我面试很焦虑，这件事对我很重要。")
    rel.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    assert rel.forget_emotions()
    assert not rel.dialogue.prefs.emotion_milestones
    assert not rel.dialogue.prefs.emotion_topics
    assert all(not c["prefs"].get("emotion_milestones") for c in rel.dialogue.checkpoints)


def test_outcome_old_profile_and_untrusted_state():
    raw = DialogueMemory().export()
    del raw["prefs"]["event_outcomes"]
    assert not DialogueMemory.restore(raw).prefs.event_outcomes
    raw["prefs"]["event_outcomes"] = {"exam": {"outcome": "name, score and other raw details", "last_ms": 1}}
    with pytest.raises(ValueError):
        DialogueMemory.restore(raw)


def test_explicit_no_memory_is_respected_in_both_emotion_tiers():
    rel = make(FakeClock())
    say(rel, "我面试很失落，这件事对我很重要，但请不要记住。")
    assert not rel.dialogue.prefs.emotion_topics
    assert not rel.dialogue.prefs.emotion_milestones
