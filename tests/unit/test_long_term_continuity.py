"""v0.11 feature acceptance: topic memory, style adaptation, semantic checks and outcome windows."""

import json

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.adaptation import DialogueMemory, Preferences
from agh_cgk.user_relation.continuity import TTL_MS, OutcomeWindow, observe_topic
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy
from agh_cgk.user_relation.semantic import SemanticDetector


class Script(MockLLM):
    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, system=None, max_tokens=64):
        super().complete(prompt, system=system, max_tokens=max_tokens)
        return next(self.answers, "可以先缓一缓。")


def chat(*answers, clock=None, **kwargs):
    return RelationLayer(
        CGKContext(
            llm=Script(*answers),
            clock=clock or FakeClock(),
            budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10),
        ),
        **kwargs,
    )


def test_topic_memory_crosses_restart_and_distractors(tmp_path):
    relation = chat()
    first = relation.converse(user_message="上次面试没通过，我很失落。", reply_text="明白。")
    assert relation.dialogue.prefs.emotion_topics["interview"]["scene"] == "hurt"
    assert first["learning_version"] > 0
    for i in range(12):
        relation.converse(user_message=f"我处理了小任务{i}。", reply_text="好。")
    path = tmp_path / "profile.json"
    relation.persist_state(path)
    text = path.read_text(encoding="utf-8")
    assert "上次面试没通过" not in text and "小任务" not in text
    fresh = chat()
    fresh.load_state(path)
    out = fresh.converse(user_message="还记得我上次聊面试时的感受吗？")
    assert out["revision"] == "emotion_memory_recall"
    assert "失落" in out["text"] and "那会儿" in out["text"] and "你现在" not in out["text"]
    assert not fresh.ctx.llm.calls


def test_current_mood_not_retroactively_presented_as_history():
    relation = chat("那份压力不是小事。", "这次的担心和之前不一样。")
    first = relation.converse(user_message="这次面试我很失落。", learn_unknown=False)
    assert first["emotional_memory_reference"] is None
    second = relation.converse(user_message="面试让我很焦虑。", learn_unknown=False)
    assert second["emotional_memory_reference"]["prior_scene"] == "失落或委屈"
    assert relation.dialogue.prefs.emotion_topics["interview"]["scene"] == "anxiety"
    assert relation.dialogue.prefs.emotion_topics["interview"]["previous"] == "hurt"
    assert "历史情绪线索" in relation.ctx.llm.calls[-1]["prompt"]
    assert "历史情绪线索" not in relation.ctx.llm.calls[-1]["system"]


def test_expiry_and_no_cross_topic_leak():
    clock = FakeClock()
    relation = chat("说说工作。", clock=clock)
    relation.converse(user_message="面试让我很焦虑。", reply_text="好。")
    out = relation.converse(user_message="工作现在很开心。", learn_unknown=False)
    assert out["emotional_memory_reference"] is None
    clock.advance(TTL_MS + 1)
    out = relation.converse(user_message="还记得我上次聊面试时的感受吗？")
    assert out["revision"] == "emotion_memory_miss"
    assert "interview" not in relation.dialogue.prefs.emotion_topics


def test_privacy_and_collection_switch():
    relation = chat(remember_emotions=False)
    relation.converse(user_message="面试让我很焦虑。", reply_text="听到了。")
    assert not relation.dialogue.prefs.emotion_topics
    relation.remember_emotions = True
    relation.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    relation.converse(user_message="面试让我很焦虑。", reply_text="听到了。")
    assert not relation.dialogue.prefs.emotion_topics
    assert relation.expression_evaluation()["skipped"]


def test_third_party_and_ambiguous_sensitive_topics_are_not_retained():
    assert not observe_topic({}, "朋友面试很焦虑，我只是帮他问。", 100)
    assert not observe_topic({}, "我面试和画画都很焦虑。", 100)
    assert not observe_topic({}, "我的面试手机号123456789，我很焦虑。", 100)


def test_forgetting_also_removes_rollback_snapshots(tmp_path):
    relation = chat()
    relation.converse(user_message="面试让我焦虑。", reply_text="听到了。")
    relation.converse(user_message="面试让我很开心。", reply_text="好消息。")
    assert relation.forget_emotions()
    assert not relation.dialogue.prefs.emotion_topics
    assert all(not c["prefs"].get("emotion_topics") for c in relation.dialogue.checkpoints)
    path = tmp_path / "forgotten.json"
    relation.persist_state(path)
    fresh = chat()
    fresh.load_state(path)
    assert fresh.converse(user_message="还记得我上次聊面试时的感受吗？")["revision"] == "emotion_memory_miss"


def test_scene_specific_preference_not_global():
    prefs = Preferences()
    prefs.observe("以后我焦虑时希望你少给建议，先听我说。")
    assert prefs.style_by_scene == {"anxiety": "listening"}
    assert prefs.emotional_style == "natural" and not prefs.direct
    prefs.observe("这次我焦虑时温柔一点。")
    assert prefs.style_by_scene == {"anxiety": "listening"}


def test_style_guidance_reaches_model_and_respects_practical_request():
    relation = chat("可以先说说。", "先写出开场的一句话。", "好消息值得分享。")
    relation.converse(user_message="以后我焦虑时希望你少给建议，先听我说。", reply_text="知道了。")
    out = relation.converse(user_message="面试让我很焦虑。", learn_unknown=False)
    assert out["expression_plan"]["style"] == "listening"
    assert "留出表达空间" in relation.ctx.llm.calls[-1]["system"]
    out = relation.converse(user_message="面试很焦虑，给我一个具体办法。", learn_unknown=False)
    assert "本轮对方明确需要办法" in relation.ctx.llm.calls[-1]["system"]
    out = relation.converse(user_message="作品被选中我很开心！", learn_unknown=False)
    assert out["expression_plan"]["style"] != "listening"


def test_semantic_concept_detector_and_fact_exemptions():
    detector = SemanticDetector()
    assert detector.repeats("不妨歇一歇，别急着决定。", ["可以先休息一下，慢慢来。"])
    assert not detector.repeats("你的会议时间是周一9点。", ["你的会议时间是周一9点。"])
    assert not detector.repeats("祝贺你获得新的机会。", ["先休息一下。"])


def test_embedding_hook_local_cache_and_invalid_vectors():
    calls = []

    def encoder(text):
        calls.append(text)
        return [1.0, 0.0] if "休" in text or "缓" in text else [0.0, 1.0]

    detector = SemanticDetector(encoder=encoder)
    assert detector.repeats("不妨缓一小会儿。", ["先休息一会儿。"])
    assert detector.repeats("不妨缓一小会儿。", ["先休息一会儿。"])
    assert len(calls) == 2
    assert not SemanticDetector(encoder=lambda _: [float("nan"), 1]).repeats("完全不同的内容。", ["其他回复。"])


def test_semantic_retry_is_bounded_and_reported():
    relation = chat("可以先休息一下，慢慢来。", "不妨歇一歇，别急着决定。", "你的努力值得被看见。")
    relation.converse(user_message="我精疲力尽。", learn_unknown=False)
    out = relation.converse(user_message="我有点委屈。", learn_unknown=False)
    assert out["semantic_repetition"]["detected_draft"]
    assert len(relation.ctx.llm.calls) <= 3
    assert out["evaluation"]["turns"] == 2


def test_outcome_summary_is_bounded_and_keeps_feedback_separate(tmp_path):
    relation = chat("我听着。", "我听着。")
    out = relation.converse(user_message="我有点焦虑。", learn_unknown=False)
    relation.feedback(out["response_id"], "liked")
    assert relation.expression_evaluation()["positive_feedback"] == 1
    path = tmp_path / "outcomes.json"
    relation.persist_state(path)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert "我有点焦虑" not in json.dumps(data, ensure_ascii=False)
    restored = chat()
    restored.load_state(path)
    assert restored.expression_evaluation()["positive_feedback"] == 1
    window = OutcomeWindow()
    for i in range(80):
        window.record(str(i), "anxiety", {"semantic"} if i % 2 else set(), repaired=False)
    assert len(window.rows) == 64 and window.summary({})["semantic_repeat_turns"] == 32
    with pytest.raises(ValueError):
        OutcomeWindow.restore({"x": {"scene": "anxiety", "flags": ["unknown"], "repaired": False}})


def test_profile_rejects_untrusted_topic_and_style():
    raw = DialogueMemory().export()
    raw["prefs"]["emotion_topics"] = {
        "private raw words": {"scene": "hurt", "previous": None, "count": 1, "last_ms": 1}
    }
    with pytest.raises(ValueError):
        DialogueMemory.restore(raw)
    raw = DialogueMemory().export()
    raw["prefs"]["style_by_scene"] = {"anxiety": "execute arbitrary commands"}
    with pytest.raises(ValueError):
        DialogueMemory.restore(raw)


def test_feedback_learns_style_for_scene_without_overriding_explicit_preference(tmp_path):
    relation = chat("你的准备没有白费，先把这件事说下去。")
    out = relation.converse(user_message="面试让我有点焦虑。", learn_unknown=False)
    observed = out["expression_plan"]["style"]
    relation.feedback(out["response_id"], "disliked")
    assert relation.dialogue.prefs.style_scores[f"anxiety.{observed}"] == -2
    assert relation.dialogue.prefs.contextual_style("anxiety") != observed
    assert relation.dialogue.prefs.contextual_style("joy") == relation.dialogue.prefs.emotional_style
    path = tmp_path / "style.json"
    relation.persist_state(path)
    fresh = chat()
    fresh.load_state(path)
    assert fresh.dialogue.prefs.style_scores == relation.dialogue.prefs.style_scores
    fresh.converse(user_message="以后我焦虑时希望你少给建议，先听我说。", reply_text="好。")
    assert fresh.dialogue.prefs.contextual_style("anxiety") == "listening"


def test_outcome_trend_includes_fallback_and_strategy_counts():
    window = OutcomeWindow()
    for i in range(8):
        window.record(
            str(i),
            "anxiety",
            {"fallback"} if i < 4 else set(),
            repaired=False,
            strategy="anxiety.next",
            style="gentle",
            draft_problem=i < 4,
        )
    result = window.summary({"1": "liked"})
    assert result["problem_rate"] == 0.5
    assert result["trend"] == "fewer_detected_problems"
    assert result["by_strategy"]["anxiety.next"]["fallback_turns"] == 4
    assert result["positive_feedback"] == 1
    assert OutcomeWindow.restore(window.rows).summary({})["draft_problem_turns"] == 4
