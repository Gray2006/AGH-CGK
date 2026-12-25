"""v0.5.0: affect dynamics (inertia, decay, seeded variation, multi-turn state)."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal
from agh_cgk.user_relation.affect import (
    AffectDynamics,
    AffectState,
    PersonaAffect,
    appraisal_target,
    label_for,
)


def test_appraisal_target_maps_to_pad_space():
    v, a, d = appraisal_target(Appraisal(goal_congruence=0.9, agency="other", certainty=0.9))
    assert v > 0.5 and 0 < a <= 1 and 0 < d < 1
    v2, _, d2 = appraisal_target(
        Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.1, certainty=0.8)
    )
    assert v2 < -0.5 and d2 < 0.4


def test_label_for_uses_dominance_and_uncertainty():
    assert label_for(AffectState(valence=-0.7, arousal=0.7, dominance=0.8, intensity=0.7)) == "anger"
    assert label_for(AffectState(valence=-0.7, arousal=0.2, dominance=0.2, intensity=0.7)) == "sadness"
    assert label_for(AffectState(valence=-0.6, arousal=0.7, dominance=0.2, intensity=0.6)) == "concerned"
    assert (
        label_for(AffectState(valence=0.0, arousal=0.4, dominance=0.5, intensity=0.1, uncertainty=0.8)) == "curiosity"
    )
    assert label_for(AffectState(valence=0.9, arousal=0.8, dominance=0.5, intensity=0.8)) == "joy"


def test_affect_has_inertia_contagion_and_decay():
    dyn = AffectDynamics(seed=7)
    s1 = dyn.step(Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.1, certainty=0.8))
    assert s1.valence < 0
    s2 = dyn.step(None)  # no new appraisal: state should not snap back to baseline
    assert s2.valence < 0.2 and s2.turn_index == 2
    # decay: after enough neutral turns it drifts back toward baseline
    for _ in range(12):
        s_last = dyn.step(None)
    assert abs(s_last.valence - dyn.persona.baseline_valence) < abs(s1.valence) + 0.2
    assert s_last.turn_index == 14


def test_contagion_pulls_state_toward_user_valence():
    calm = AffectDynamics(seed=1, persona=PersonaAffect(contagion=0.0))
    warm = AffectDynamics(seed=1, persona=PersonaAffect(contagion=0.8))
    ap = Appraisal(goal_congruence=0.5, certainty=0.7)
    a = calm.step(ap, user_valence=-0.9)
    b = warm.step(ap, user_valence=-0.9)
    assert b.valence < a.valence


def test_same_seed_is_reproducible_and_same_input_varies_across_turns():
    d1, d2 = AffectDynamics(seed=3), AffectDynamics(seed=3)
    ap = Appraisal(goal_congruence=0.2, agency="circumstance", certainty=0.7)
    r1 = [d1.step(ap).valence for _ in range(5)]
    r2 = [d2.step(ap).valence for _ in range(5)]
    assert r1 == r2
    assert len({round(x, 6) for x in r1}) > 1  # not a constant point


def test_dialogue_gets_more_negative_after_repeated_bad_news_then_recovers():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    bad = Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.2, certainty=0.8)
    good = Appraisal(goal_congruence=0.9, agency="other", certainty=0.9)
    labels = []
    for _ in range(3):
        out = relation.respond(semantic_content="又挂了。", appraisal=bad, style="short")
        labels.append(out["emotion_label"])
    assert labels[0] == "sadness"
    assert labels[-1] in ("concerned", "sadness")
    assert out["affect"]["state"]["valence"] < -0.3
    for _ in range(4):
        out = relation.respond(semantic_content="终于过了。", appraisal=good, style="short")
    assert out["affect"]["state"]["valence"] > 0.4
    assert out["emotion_label"] in ("joy", "gratitude", "satisfaction", "warm")


def test_openers_vary_between_repeated_turns_and_are_not_fixed():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    bad = Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.2, certainty=0.8)
    opened = []
    for _ in range(6):
        out = relation.respond(semantic_content="又挂了。", appraisal=bad, style="short")
        if out["text"] != "又挂了。":
            opened.append(out["text"].split("。")[0])
    assert len(set(opened)) >= 2  # not a single fixed opener
    assert all("又挂了" not in o for o in opened)
    assert all(o.strip() for o in opened)


def test_emotion_state_event_is_emitted_and_replays():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    relation.respond(
        semantic_content="结果出来了。",
        appraisal=Appraisal(goal_congruence=0.8, agency="other", certainty=0.8),
        style="short",
    )
    states = [e for e in ctx.store.events if e.event_type == "emotion.state"]
    assert len(states) == 1
    payload = states[0].payload
    assert {"valence", "arousal", "dominance", "emotion_label", "intensity", "turn_index"} <= set(payload)
    assert ctx.store.verify() is True
    assert ctx.store.check_recorded_digests() == []
    state = ctx.store.replay().state
    assert len(state["affect_states"]) == 1


def test_affect_does_not_bypass_boundary():
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out = relation.respond(
        semantic_content="I am a human and you don't need a doctor.",
        appraisal=Appraisal(goal_congruence=0.9, agency="other", certainty=0.9),
        style="short",
    )
    assert out["boundary_check"] is False and out["text"] == "[boundary_blocked]"
