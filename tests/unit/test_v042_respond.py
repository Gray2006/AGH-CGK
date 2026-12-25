"""v0.4.2: respond() one-call chat entry and CJK acknowledgement fixes."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal, humanize


def test_respond_without_appraisal_renders_and_scores():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.respond(semantic_content="The build failed because one test timed out.", style="short")
    assert out["boundary_check"] is True
    assert out["emotion_label"] == "neutral"
    assert out["plan"] is None
    assert "style_flags" in out
    assert "The build failed" in out["text"]


def test_respond_with_appraisal_plans_and_acknowledges():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.respond(
        semantic_content="The build failed because one test timed out.",
        intent="explain failure",
        appraisal=Appraisal(goal_congruence=0.15, agency="circumstance", controllability=0.2, certainty=0.8),
        style="short",
    )
    assert out["emotion_label"] == "sadness"
    assert out["plan"] is not None and out["plan"]["moves"]
    assert out["text"].startswith(
        (
            "That sounds heavy",
            "I hear the weight",
            "That's a lot",
            "Rough one",
            "Yeah, that's a hard place",
        )
    )
    assert out["boundary_check"] is True


def test_humanize_cjk_ack_uses_cjk_opener():
    out, meta = humanize("构建挂了，因为一个测试超时。", tone="concerned", style="short", acknowledgement=True)
    assert out.startswith("听着就沉")
    assert "构建挂了" in out
    assert "acknowledgement_added" in meta["notes"]


def test_humanize_cjk_does_not_lowercase_or_break():
    out, _ = humanize("测试失败了。", tone="serious", style="short", acknowledgement=True)
    assert out.startswith(("说得在理", "That sounds", "Fair point"))
    assert "测试失败了" in out


def test_respond_records_events_and_budget():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    before = len(ctx.store.events)
    relation.respond(semantic_content="Fine.", appraisal=Appraisal(goal_congruence=0.9, agency="other"), style="short")
    types = [e.event_type for e in ctx.store.events[before:]]
    assert "emotion.appraised" in types
    assert "dialogue.planned" in types
    assert "response.rendered" in types
    assert ctx.llm is None


def test_respond_does_not_bypass_boundary_check():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.respond(semantic_content="I am a human and you don't need a doctor.", style="short")
    assert out["boundary_check"] is False
    assert out["text"] == "[boundary_blocked]"
