"""Cross-day observations, forecast integrity and explicit emotional context."""

from pathlib import Path

import pytest
from test_cognitive_kernel import context, make, sources
from test_long_term_continuity import chat

from agh_cgk import research_progress
from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, AutonomyPolicy, ResearchTopic
from agh_cgk.user_relation.nuance import read_affect


def test_goal_survives_restart_and_reopens_on_suspension(tmp_path):
    ctx = context()
    topics = (ResearchTopic("root", "root"), ResearchTopic("finish", "finish", requires=("root",)))
    policy = AutonomyPolicy(enabled=True, research_daily=1)

    def restart():
        return make(tmp_path, topics=topics, policy=policy, provider=MockRetriever(sources("root") + sources("finish")))

    k = restart()
    start = ctx.clock.now_ms()
    plan = k.research_plan(ctx)
    assert not plan["goals"]
    assert plan["choices"][0]["promotion_forecast"] == 0.5
    result = k.tick(ctx)
    assert result["status"] == "promoted" and result["goal"] == "finish"
    stopped = k.research_plan(ctx)
    assert not stopped["choices"]
    assert stopped["goals"]["finish"]["remaining"] == ["finish"]
    initial = stopped["calibration"]["acquisition"]
    assert initial["samples"] == 1 and initial["brier"] == 0.25 and initial["bias"] == -0.5
    ctx.clock.advance(DAY)
    k = restart()
    next_plan = k.research_plan(ctx)["choices"][0]
    assert next_plan["promotion_forecast"] == 0.6667
    out = k.tick(ctx)
    assert out["topic"] == "finish" and out["promotion_forecast"] == next_plan["promotion_forecast"]
    done = restart().research_plan(ctx)["goals"]["finish"]
    assert done["status"] == "achieved" and done["started"] == start and done["last_at"] == start + DAY
    assert done["completed"] == done["total"] == done["attempts"] == 2
    with k.skill_store.edit() as loop:
        loop.ctx.skills.get("skill:root").pending_recheck = True
    reopened = restart().research_plan(ctx)["goals"]["finish"]
    assert reopened["status"] == "suspended" and reopened["completed"] == 0


def test_induce_repeated_issue_but_keep_authorized_query(tmp_path):
    ctx = context()
    topics = tuple(ResearchTopic(t, t) for t in ("alpha", "beta", "gamma", "delta"))
    provider = MockRetriever([sources(t.query)[0] for t in topics])
    k = make(
        tmp_path,
        topics=topics,
        provider=provider,
        policy=AutonomyPolicy(enabled=True, research_daily=4, require_source_diversity=True),
    )
    for _ in range(3):
        assert k.tick(ctx)["research_quality"]["verdict"] == "single_origin"
    plan = k.research_plan(ctx)
    assert plan["calibration"]["acquisition"]["recurring_issue"] == "single_origin"
    candidate = plan["choices"][0]
    assert "distinct sources" in candidate["question"] and candidate["promotion_forecast"] == 0.25
    assert k.tick(ctx)["status"] != "promoted"
    assert provider.calls[-1]["query"] == candidate["topic"]
    report = k.research_plan(ctx)["calibration"]
    assert report["acquisition"]["signal"] == "overestimate"
    assert report["review"]["samples"] == 0


def test_bounded_history_excludes_interrupted_attempts_and_avoids_false_transfer():
    topics = {}
    act = {"topic": "demo", "goal": "demo", "phase": "acquisition", "promotion_forecast": 0.25}
    for i in range(25):
        research_progress.remember(topics, act, i, "rejected", {"verdict": "single_origin"})
    research_progress.remember(topics, act, 26, "snapshot_conflict", {})
    rows = research_progress.observations(topics, {"demo"})
    assert len(rows) == 15
    assert research_progress.summarize(rows)["recurring_issue"] is None
    assert research_progress.forecast(rows, "demo", "review") == 0.5
    assert not research_progress.observations(topics, {"unrelated"})


@pytest.mark.parametrize(
    ("query", "cue"),
    [
        ("我本以为会通过，结果没过，很失望。", "expectation_gap"),
        ("因为一直没收到通知，我有点焦虑。", "waiting"),
        ("我终于等到了答复，松了口气。", "uncertainty_resolved"),
        ("我的努力没人看见，我很委屈。", "effort_unseen"),
        ("因为面试改期，我很紧张。", "stated"),
        ("我也说不上来为啥，今天特别难过。", "unknown"),
        ("我不知道为什么一直没等到面试结果，有点焦虑。", "waiting"),
        ("我不知道为什么这么难过。", "unknown"),
        ("我不知道怎么回事，就是很难过。", "unknown"),
        ("我一直没等到回音，有点焦虑。", "waiting"),
        ("我很难过，不知道为什么。", "unknown"),
    ],
)
def test_appraisal_uses_explicit_local_evidence(query, cue):
    reading = read_affect(query)
    assert reading.cause_cue == cue
    assert reading.guide(lean=True)
    if cue == "unknown":
        assert "具体缘由" not in reading.guide()


@pytest.mark.parametrize(
    "query",
    [
        "我不知道为什么灯没亮，有些担心。",
        "我不是因为面试改期才紧张。",
        "如果一直没收到通知，我可能会焦虑。",
        "朋友说“因为面试改期，我很紧张。”",
        "我朋友一直没收到通知，很焦虑。",
        "我因为没收到通知而焦虑吗？",
        "我之前一直没收到消息很紧张，但现在开心了。",
    ],
)
def test_appraisal_abstains(query):
    assert not read_affect(query).cause_cue


def test_no_raw_cause_in_system_or_profile(tmp_path):
    rel = chat("突然改期，确实容易让人紧张。")
    out = rel.converse(user_message="因为私密标记ZX改期，我很紧张。", learn_unknown=False)
    assert out["affective_reading"]["cause_cue"] == "stated"
    prompt = rel.ctx.llm.calls[-1]["system"]
    assert "对方自己说出的原因" in prompt and "私密标记ZX" not in prompt
    target = tmp_path / "saved.json"
    rel.persist_state(str(target))
    assert "私密标记ZX" not in target.read_text(encoding="utf-8")


def test_bias_correction_is_bounded_and_phase_specific():
    rows = [{"topic": "a", "phase": "acquisition", "prediction": 0.9, "status": "rejected", "verdict": "diverse"}] * 4
    assert research_progress.forecast(rows, "b", "acquisition") == 0.15
    assert research_progress.forecast(rows, "b", "review") == 0.5
    for r in rows:
        r.update(prediction=0.1, status="promoted")
    assert research_progress.summarize(rows)["signal"] == "underestimate"
    assert research_progress.forecast(rows, "b", "acquisition") == 0.85


def test_cause_does_not_cross_sentence_boundaries():
    assert read_affect("我不知道为什么灯没亮。我本以为会过，结果落选了，很失望。").cause_cue == "expectation_gap"


def test_timeline_only_changes_prompts_for_explicit_cues(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from appraisal_timeline import PromptProbe, run

    base = run(PromptProbe(), tmp_path / "base", True)
    trial = run(PromptProbe(), tmp_path / "trial", False)
    assert len(base) == len(trial) == 10
    for before, after in zip(base, trial, strict=True):
        assert after["observed"] == after["expected"]
        assert not before["observed"]
        assert bool(after["expected"]) == (before["prompt_hash"] != after["prompt_hash"])
        assert before["reply"] is after["reply"] is None


def test_recovery_retires_only_older_same_topic_failures():
    topics = {}

    def record(topic, at, status="rejected", verdict="single_origin"):
        action = {"topic": topic, "goal": str(at), "phase": "acquisition", "promotion_forecast": 0.5}
        research_progress.remember(topics, action, at, status, {"verdict": verdict})

    def report():
        return research_progress.summarize(research_progress.observations(topics, [*topics, "a", "b", "c"])[::-1])

    record("a", 1)
    record("b", 2)
    record("b", 3)
    record("c", 4, "promoted", "diverse")
    record("a", 5, "unchanged", "diverse")
    assert report()["recurring_issue"] == "single_origin"
    record("a", 6, "promoted", "diverse")
    assert report()["recurring_issue"] is None
    assert report()["samples"] == 6 and report()["brier"] == 0.25
    record("a", 7)
    assert report()["recurring_issue"] == "single_origin"


def test_unknown_feeling_does_not_license_a_diagnosis():
    from agh_cgk.user_relation.expression import ExpressionPlan, expression_fallback, expression_issues

    plan = ExpressionPlan(scene="hurt")
    query = "我也说不上来为啥，今天特别难过。"
    assert expression_issues(plan, "你难过，可能是因为工作压力太大。", query=query) == ("invented_cause",)
    assert not expression_issues(plan, "你难过，原因还说不清。", query=query)
    first = expression_fallback(plan, query, [])
    assert "为什么" in first
    assert expression_fallback(plan, query, [first]) != first


def test_expected_feeling_is_not_present_feeling():
    assert not read_affect("我本以为今天会很难过，结果没有。").current
    assert read_affect("我本以为会紧张，结果很开心。").current == ("joy",)
