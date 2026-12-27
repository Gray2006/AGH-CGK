"""Closed-loop research and expression changes use bounded, attributable outcomes."""

import pytest
from test_cognitive_kernel import context, make, sources
from test_long_term_continuity import chat

from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, AutonomyPolicy, ResearchTopic
from agh_cgk.user_relation.continuity import OutcomeWindow
from agh_cgk.user_relation.expression import ExpressionPlan, expression_fallback
from agh_cgk.user_relation.nuance import read_affect


def test_autonomous_follow_through_after_restart(tmp_path):
    ctx = context()
    topics = (
        ResearchTopic("base", "base"),
        ResearchTopic("child", "child", requires=("base",)),
        ResearchTopic("zzz", "zzz", priority=0.9),
    )
    policy = AutonomyPolicy(enabled=True, research_daily=2)

    def restart():
        return make(
            tmp_path,
            topics=topics,
            policy=policy,
            provider=MockRetriever(sources("base") + sources("child") + sources("zzz")),
        )

    first = restart().tick(ctx)
    assert first["focus"] == "prerequisite" and first["unlocked_topics"] == ["child"]
    second = restart().tick(ctx)
    assert second["topic"] == "child" and second["focus"] == "follow_through"
    assert second["status"] == "promoted" and "base" in second["question"]
    assert restart().tick(ctx)["status"] == "idle_or_cap"
    ctx.clock.advance(DAY)
    assert restart().tick(ctx)["topic"] == "zzz"
    assert restart().store.snapshot()["last_user"] is None


def test_stable_recheck_still_runs(tmp_path):
    k = make(tmp_path)
    ctx = context()
    assert k.tick(ctx)["focus"] == "coverage"
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["focus"] == "recheck"
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["focus"] == "stable_recheck"


def declining():
    rel = chat(longitudinal_feedback=True)
    m = rel.dialogue
    for i in range(8):
        rid = f"base-{i}"
        m.moves[rid] = "listen.space"
        m.expression_moves[rid] = "anxiety.uncertainty"
        m.outcomes.record(rid, "anxiety", set(), repaired=False, strategy=m.expression_moves[rid], model_calls=1)
        rel.feedback(rid, "liked" if i < 4 else "disliked")
    return rel


def test_substitutions_verified_on_new_feedback_only(tmp_path):
    rel = declining()
    answers = (
        "等面试消息的时间真难熬。",
        "还没出结果，心里难免没底。",
        "几天没收到回音了，确实容易悬着。",
        "通知没来之前，这份担心很难一下子放下。",
        "等待本身就很磨人。",
    )
    path = str(tmp_path / "profile.json")
    for i, reply in enumerate(answers):
        rel.persist_state(path)
        rel = chat(reply, longitudinal_feedback=True)
        rel.load_state(path)
        out = rel.converse(user_message=f"等面试结果第{i + 1}天，我还是很担心。", learn_unknown=False)
        assert out["expression_plan"]["approach"] == "space"
        rid = out["response_id"]
        assert bool(rel.dialogue.outcomes.rows[rid]["replaced"]) == bool(i)
        rel.feedback(rid, "liked")
        review = rel.expression_evaluation()["replacement_review"]
        if not i:
            assert not review
        else:
            report = review["anxiety.uncertainty->anxiety.space"]
            assert report["samples"] == i
            assert report["verdict"] == ("improved" if i == 4 else "insufficient")
    assert rel.rollback_learning()
    assert rel.expression_evaluation()["replacement_review"]["anxiety.uncertainty->anxiety.space"]["samples"] == 3


@pytest.mark.parametrize("kind", ["rejected", "flagged", "unrated"])
def test_trials_stop_without_valid_support(kind):
    rel = declining()
    ledger = rel.dialogue.outcomes
    old = "anxiety.uncertainty"
    rated = rel.dialogue.rated.copy()
    assert ledger.strategy_trials(rated) == {old: "anxiety.space"}
    for i in range(4 if kind == "unrated" else 1):
        ledger.record(
            str(i),
            "anxiety",
            {"fallback"} if kind == "flagged" else set(),
            repaired=False,
            strategy="anxiety.space",
            replaced=old,
            model_calls=1,
        )
    if kind == "rejected":
        rated["0"] = "corrected"
    assert not ledger.strategy_trials(rated)
    if kind != "rejected":
        assert not ledger.replacement_review(rated)
    ledger.rows["0"]["replaced"] = "hurt.detail"
    with pytest.raises(ValueError):
        OutcomeWindow.restore(ledger.rows)


@pytest.mark.parametrize(
    ("text", "hint"),
    [
        ("我松了口气，又觉得内疚", "责任"),
        ("我又开心又羡慕", "比较"),
        ("我既期待又紧张", "盼着"),
        ("我生气，也很委屈", "谁对谁错"),
        ("我很自豪，也有点空落落", "目标"),
        ("我很开心，但也很想念她", "牵挂"),
    ],
)
def test_mixed_feelings_grounded_and_varied(text, hint):
    reading = read_affect(text)
    assert hint in reading.guide()
    plan = ExpressionPlan(scene=reading.scene)
    first = expression_fallback(plan, text, [])
    second = expression_fallback(plan, text, [first])
    assert first != second
    assert expression_fallback(plan, text, [first, second]) == first


@pytest.mark.parametrize(
    "text",
    [
        "我本来很期待，现在只剩紧张",
        "同事很开心也很羡慕",
        "如果我既期待又紧张呢",
        "我并不期待，只是紧张",
        "他说“我开心又羡慕”",
    ],
)
def test_dont_merge_unrelated_cues(text):
    assert read_affect(text).paired_expression() is None


def test_conversation_guidance_uses_only_fixed_hints():
    rel = chat("这件事有点难消化。")
    rel.dialogue.history = [("你好", "私人标记A？"), ("还好", "私人标记B？")]
    rel.converse(user_message="我松了口气，又觉得内疚。", learn_unknown=False)
    system = rel.ctx.llm.calls[-1]["system"]
    assert "判定责任" in system and "陈述句收尾" in system
    assert "私人标记" not in system


def test_research_detects_a_weak_skill_and_requires_new_outcomes(tmp_path):
    ctx = context()
    k = make(tmp_path)
    assert k.tick(ctx)["status"] == "promoted"
    k.skill_store.refresh(ctx)
    version = ctx.skills.active("skill:queue").version

    def grade(sample, passed):
        return k.skill_store.record_outcome("skill:queue", version, sample_id=sample, passed=passed)

    grade("private-sample-1", False)
    assert grade("private-sample-1", False)["duplicate"]
    assert not k.skill_store.active_failure_flags()["skill:queue"]
    grade("private-sample-2", False)
    assert k.tick(ctx)["status"] == "idle_or_cap"
    ctx.clock.advance(DAY)
    k = make(tmp_path)
    review = k.tick(ctx)
    assert review["focus"] == "failure_review" and review["status"] == "unchanged"
    assert "counterexamples" in review["question"]
    assert "private-sample" not in str(k.store.snapshot())
    assert k.skill_store.active_failure_flags()["skill:queue"]
    grade("private-sample-3", True)
    assert not k.skill_store.active_failure_flags()["skill:queue"]
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["focus"] == "stable_recheck"


def test_prior_success_does_not_mask_failed_replacement():
    rel = declining()
    m = rel.dialogue
    rated = m.rated.copy()
    for i in range(8):
        rid = f"new-{i}"
        m.outcomes.record(
            rid,
            "anxiety",
            set(),
            repaired=False,
            strategy="anxiety.space",
            replaced="anxiety.uncertainty" if i >= 4 else "",
            model_calls=1,
        )
        rated[rid] = "liked" if i < 4 else "disliked"
    report = m.outcomes.replacement_review(rated)["anxiety.uncertainty->anxiety.space"]
    assert report == {"baseline_positive": 0, "samples": 4, "positive": 0, "verdict": "no_gain"}
    assert not m.outcomes.strategy_trials(rated)
    assert not m.outcomes.strategy_rollbacks(rated)


def test_load_pre_trial_rows_and_ignore_unattributed_votes():
    window = OutcomeWindow()
    window.record("old", "anxiety", set(), repaired=False, strategy="anxiety.space", model_calls=1)
    del window.rows["old"]["replaced"]
    restored = OutcomeWindow.restore(window.rows)
    assert not restored.replacement_review({"old": "liked"})


def test_trial_never_replaces_concrete_help():
    rel = declining()
    out = rel.converse(user_message="面试结果让我很焦虑，给我一个具体办法。", learn_unknown=False)
    assert rel.dialogue.moves[out["response_id"]].startswith("help.")
    assert not rel.dialogue.outcomes.rows[out["response_id"]]["replaced"]
