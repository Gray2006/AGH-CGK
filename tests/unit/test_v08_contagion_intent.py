"""v0.8.0: user valence contagion, semantic intent learning, learned phrases + custom."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal
from agh_cgk.user_relation.emotion import infer_user_valence
from agh_cgk.user_relation.voice import VoiceLearner


def test_infer_user_valence_positive_negative_neutral():
    assert infer_user_valence("今天被裁了，好难过") < -0.4
    assert infer_user_valence("太好了，全绿了，谢谢") > 0.4
    assert infer_user_valence("帮我看下这个函数") == 0.0


def test_converse_contagion_moves_affect_toward_user_valence():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.converse(user_message="今天被裁了，好难过", reply_text="被裁确实很突然，先缓一缓。", style="short")
    assert out["affect"]["state"]["valence"] < 0.0


def test_respond_accepts_user_valence_param():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    a = relation.respond(
        semantic_content="结果出来了。",
        appraisal=Appraisal(goal_congruence=0.5, certainty=0.7),
        user_valence=-0.9,
        style="short",
    )
    assert a["affect"]["state"]["valence"] < 0.0


def test_semantic_intent_learning_more_than_particles():
    v = VoiceLearner()
    # a plain short sentence without particles should still be learnable via cue words
    adopted = v.learn_from_dialogue("这也太离谱了", tone="concerned")
    assert adopted or v.profile.learned_phrases
    v2 = VoiceLearner()
    v2.learn_from_dialogue("辛苦了，谢谢", tone="warm")
    assert "谢谢" in v2.profile.learned_phrases.get("close", [])


def test_learn_phrase_rejects_too_long_and_dedups():
    v = VoiceLearner()
    assert v.learn_phrase("acknowledge", "x" * 20) is False
    assert v.learn_phrase("acknowledge", "真的啊") is True
    assert v.learn_phrase("acknowledge", "真的啊") is False
    assert v.profile.learned_phrases["acknowledge"].count("真的啊") == 1


def test_learned_phrase_used_in_respond_openings():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    relation.voice.learn_phrase("acknowledge", "真的啊", weight=4.0)
    bad = Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.2, certainty=0.8)
    openings = []
    for _ in range(8):
        out = relation.respond(semantic_content="又挂了。", appraisal=bad, style="short")
        openings.append(out["voice"]["opening"])
    assert any("真的啊" in o for o in openings if o)
