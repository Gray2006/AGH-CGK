"""v0.6.1: converse(), reply_with_llm(), feedback affect nudge, state persistence."""

from __future__ import annotations

import pytest

from agh_cgk.adapters.llm import MockLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal
from agh_cgk.user_relation.emotion import infer_appraisal


def _ctx_with_llm(reply: str = "构建挂在解析那步，我先定位空输入分支。") -> tuple[CGKContext, str]:
    ctx = CGKContext(clock=FakeClock())
    ctx.llm = MockLLM({"又挂了，改了三遍都没好": reply})
    return ctx, "又挂了，改了三遍都没好"


def test_infer_appraisal_reads_negative_and_positive_cues():
    neg = infer_appraisal("又挂了，改了三遍都没好，崩溃")
    assert neg.goal_congruence < 0.3
    pos = infer_appraisal("终于全绿了，谢谢")
    assert pos.goal_congruence > 0.7
    neutral = infer_appraisal("帮我看下这个函数")
    assert neutral.goal_congruence == 0.5


def test_converse_with_reply_text_is_local_and_learns_unknown_term():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    relation.curiosity.lookup = lambda term: [
        {
            "term": term,
            "definition": "松弛感：紧张解除后松下来的状态。",
            "category": "emotion",
            "source_uri": "mock://dict/relax",
            "license": "cc0",
            "confidence": 0.8,
        }
    ]
    out = relation.converse(
        user_message="松しみ是什么意思",
        reply_text="松弛感是紧张解除后松下来的状态。",
    )
    assert out["boundary_check"] is True
    assert out["emotion_label"] in ("sadness", "concerned", "curiosity", "neutral")
    assert "inferred_appraisal" in out


def test_converse_with_llm_calls_llm_and_sets_system_prompt():
    ctx, message = _ctx_with_llm()
    relation = RelationLayer(ctx)
    out = relation.converse(user_message=message, style="short")
    assert out["boundary_check"] is True
    assert out["llm_tokens"]["in"] > 0 and out["llm_tokens"]["out"] > 0
    assert ctx.llm.calls and ctx.llm.calls[-1]["system"]
    assert "内在状态" in ctx.llm.calls[-1]["system"]
    assert out["system_prompt_hash"]
    # budget was reserved for execution purpose and spent
    assert ctx.adapter.spent("execution").compute_units > 0


def test_reply_with_llm_requires_llm():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    with pytest.raises(RuntimeError):
        relation.reply_with_llm(user_message="hi")


def test_feedback_nudges_affect_state():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.respond(
        semantic_content="构建挂了。", appraisal=Appraisal(goal_congruence=0.1, agency="circumstance")
    )
    before = relation.affect.state.valence
    res = relation.feedback(out["response_id"], "liked")
    assert relation.affect.state.valence > before
    assert "affect" in res


def test_persist_and_load_state_roundtrip(tmp_path):
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.respond(
        semantic_content="又挂了。",
        appraisal=Appraisal(goal_congruence=0.1, agency="circumstance", certainty=0.8),
        style="short",
    )
    relation.feedback(out["response_id"], "liked", note="简明点")
    path = tmp_path / "state.json"
    saved = relation.persist_state(str(path))
    assert saved["voice_turns"] == 1
    ctx2 = CGKContext(clock=FakeClock())
    other = RelationLayer(ctx2)
    loaded = other.load_state(str(path))
    assert loaded["loaded"] is True
    assert other.affect.state.valence == relation.affect.state.valence
    assert other.voice.profile.turns == relation.voice.profile.turns


def test_load_state_missing_file_is_noop(tmp_path):
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    assert relation.load_state(str(tmp_path / "nope.json"))["loaded"] is False
