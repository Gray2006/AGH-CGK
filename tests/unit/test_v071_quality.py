"""v0.7.1: quality self-check, colloquial composition, human-likeness echo/overlap."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal, HumanLikenessScorer
from agh_cgk.user_relation.quality import DialogueQualityChecker, echo_rate, overlap_with_previous
from agh_cgk.user_relation.renderer import humanize
from agh_cgk.user_relation.voice import VoiceLearner


def test_echo_rate_flags_off_topic_reply():
    assert echo_rate("构建为什么在空输入时失败", "我看了下日志，磁盘空间够") < 0.35
    assert echo_rate("构建为什么在空输入时失败", "构建在空输入时解析失败，因为函数返回了 None") > 0.5


def test_overlap_with_previous_detects_repetition():
    prev = ["构建挂在解析那步，先看空输入分支"]
    assert overlap_with_previous("构建挂在解析那步，先看空输入分支吧", prev) > 0.7
    assert overlap_with_previous("我先看部署脚本的时间戳", prev) < 0.3


def test_quality_checker_returns_warnings_for_bad_replies():
    checker = DialogueQualityChecker()
    report = checker.check(query="构建为什么失败", reply="这是一段与问题完全无关而且很长" + "的" * 90 + "内容。")
    assert any("off_topic" in w for w in report.warnings)
    assert any("long" in w for w in report.warnings)
    assert report.score < 0.7


def test_quality_checker_detects_repetitive_opener():
    checker = DialogueQualityChecker()
    for i in range(4):
        checker.check(query="问题", reply=f"好的，处理第{i}个")
    report = checker.check(query="问题", reply="好的，处理第五个")
    assert any("repetitive_opener" in w for w in report.warnings)


def test_quality_checker_detects_overlap_and_ai_tell():
    checker = DialogueQualityChecker()
    first = checker.check(query="token 校验函数干嘛的", reply="它负责校验 token 并返回用户 id")
    assert first.warnings == ()
    second = checker.check(
        query="token 校验返回什么",
        reply="As an AI, 它负责校验 token 并返回用户 id",
        previous=["它负责校验 token 并返回用户 id"],
    )
    assert any("repeat" in w for w in second.warnings)
    assert any("ai_tell" in w for w in second.warnings)


def test_colloquialize_softens_written_connectives():
    out, _ = humanize("因此我们需要尽快检查，是否应当修改。", tone="serious", style="short")
    assert "因此" not in out
    assert "所以" in out and "赶紧" in out and "是不是" in out


def test_composition_is_colloquial_and_varies():
    v = VoiceLearner()
    outs = [v.composition(tone="concerned", cjk=True, turn=i) for i in range(10)]
    assert len(set(outs)) >= 5
    assert any(("吧" in o or "啊" in o or "呢" in o or "唉" in o or "嗯" in o) for o in outs)
    assert any("顶不住" in o or "堵" in o or "难受" in o for o in outs)
    # no stale fixed skeleton
    assert all(o.split("。")[0].strip() for o in outs)


def test_respond_reports_quality_and_includes_query():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.respond(
        semantic_content="构建在空输入时解析失败。",
        query="构建为什么在空输入时失败",
        appraisal=Appraisal(goal_congruence=0.2, agency="circumstance", certainty=0.8),
        style="short",
    )
    assert "quality" in out
    assert out["quality"]["echo"] > 0.5
    assert out["quality_warnings"] == []


def test_converse_with_llm_reports_quality():
    from agh_cgk.adapters.llm import RuleLLM

    ctx = CGKContext(clock=FakeClock())
    ctx.llm = RuleLLM({"构建": "构建在空输入时解析失败，函数返回了 None。"})
    relation = RelationLayer(ctx)
    out = relation.converse(user_message="构建为什么在空输入时失败", style="short")
    assert out["quality"]["echo"] > 0.5
    assert "quality_warnings" in out


def test_human_likeness_penalizes_off_topic_and_repeat():
    scorer = HumanLikenessScorer(ideal_min_words=5, ideal_max_words=60)
    on_topic = scorer.score("构建在空输入时解析失败，函数返回了 None。", query="构建为什么在空输入时失败")
    off_topic = scorer.score("今天天气不错，出去走走吧。", query="构建为什么在空输入时失败")
    assert on_topic.total > off_topic.total
    repeat = scorer.score(
        "构建挂在解析那步先看空输入分支",
        query="构建为什么失败",
        previous=["构建挂在解析那步先看空输入分支"],
    )
    assert "repeat_overlap" in repeat.notes


def test_learn_from_dialogue_adopts_intent_cues():
    v = VoiceLearner()
    adopted = v.learn_from_dialogue("辛苦了谢谢", tone="warm")
    assert "谢谢" in adopted or any("谢谢" in p for p in v.profile.learned_phrases.get("close", []))
    v2 = VoiceLearner()
    adopted2 = v2.learn_from_dialogue("真是烦死了", tone="concerned")
    assert any("烦" in p for p in "".join(adopted2)) or v2.profile.learned_phrases.get("acknowledge")


def test_respond_alternates_learned_bank_and_composition():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    bad = Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.2, certainty=0.8)
    openings = []
    for _ in range(8):
        out = relation.respond(semantic_content="又挂了。", appraisal=bad, style="short")
        openings.append(out["voice"]["opening"])
    non_empty = [o for o in openings if o]
    assert len(non_empty) >= 6
    assert len(set(non_empty)) >= 4
