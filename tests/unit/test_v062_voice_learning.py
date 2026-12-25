"""v0.6.2: dialogue-driven phrase learning and composition."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal
from agh_cgk.user_relation.voice import VoiceLearner


def test_observe_user_text_extracts_short_expressions():
    v = VoiceLearner()
    found = v.observe_user_text("确实啊，这也太烦了吧，哈哈哈")
    assert "确实啊" in found
    assert "哈哈哈" in found
    assert all(len(f) <= 10 for f in found)
    assert v.observe_user_text("这个函数返回 None") == []


def test_learn_from_user_text_adds_phrases_and_pick_can_use_them():
    v = VoiceLearner(seed=1)
    adopted = v.learn_from_user_text("真的啊，太顶了", function="acknowledge")
    assert adopted
    assert any(p == "真的啊" for p in v.profile.learned_phrases.get("acknowledge", []))
    # high weight learned phrase can be selected
    v.learn_phrase("acknowledge", "真的啊", weight=4.0)
    picks = {v.pick("acknowledge", cjk=True, turn=i) for i in range(30)}
    assert "真的啊" in picks


def test_composition_produces_novel_short_phrases():
    v = VoiceLearner()
    composed = {v.composition(tone="concerned", cjk=True, turn=i) for i in range(6)}
    assert len(composed) >= 2
    assert all(c.strip() for c in composed)
    en = v.composition(tone="serious", cjk=False, turn=1)
    assert en.startswith(("Fair", "Right", "Okay", "Look"))


def test_respond_mixes_composed_openings_across_turns():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    bad = Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.2)
    openings = []
    for _ in range(6):
        out = relation.respond(semantic_content="又挂了。", appraisal=bad, style="short")
        openings.append(out["voice"]["opening"])
    assert len({o for o in openings if o}) >= 3


def test_converse_adopts_user_phrases():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.converse(user_message="真的啊，这也太烦了吧", reply_text="确实，这个分支写反了。", style="short")
    assert out["adopted_phrases"]
    assert relation.voice.profile.learned_phrases.get("acknowledge")
