import sqlite3
from dataclasses import replace

import pytest
from test_kernel import create

from agh_cgk.cognitive.affect_memory import AffectObservation, AffectTimeline, AffectTransition
from agh_cgk.runtime.budget import LeaseConflict


def event(
    event_id="a",
    *,
    scope="private",
    subject="alice",
    source="first",
    at=1,
    known=1,
    moods=(("anxiety", 5000), ("hope", 3000)),
    intent="listen",
    context="work",
    episode="presentation",
    previous=None,
):
    return AffectTransition(
        AffectObservation(event_id, scope, subject, "person", source, at, known, moods, intent, True),
        context,
        episode,
        previous,
    )


def current(db, **kwargs):
    arguments = {
        "scope": "private",
        "subject": "alice",
        "context": "work",
        "episode": "presentation",
        "effective_ms": 12,
        "known_ms": 12,
        "max_age_ms": 20,
    }
    return db.current_transition(**{**arguments, **kwargs})


def test_explicit_mixed_state_evolves_across_restart_and_as_of(tmp_path):
    p = tmp_path / "affect"
    db = AffectTimeline(p)
    a = event()
    b = event(
        "b", source="after", at=8, known=10, moods=(("relief", 8000), ("joy", 4000)), intent="celebrate", previous="a"
    )
    assert db.record_transition(a, consent=True)
    assert db.record_transition(b, consent=True)
    assert not db.record_transition(b, consent=True)
    db = AffectTimeline(p)
    assert current(db, effective_ms=9, known_ms=9)["evidence"] == ("a",)
    assert current(db, effective_ms=9, known_ms=10)["evidence"] == ("b",)
    assert current(db)["emotions"] == (("joy", 4000), ("relief", 8000))
    assert current(db)["intent"] == "celebrate"
    assert current(db, max_age_ms=2)["state"] == "unknown"
    # Existing generic state has not gained any new report.
    assert db.current("private", "alice", "person", effective_ms=12, known_ms=12, max_age_ms=20)["state"] == "unknown"


def test_independent_contexts_never_mix_or_infer_predecessors(tmp_path):
    db = AffectTimeline(tmp_path / "affect")
    a = event()
    db.record_transition(a, consent=True)
    db.record_transition(
        event("b", source="home", context="home", at=5, known=5, moods=(("calm", 8000),), intent="discuss"),
        consent=True,
    )
    assert current(db)["evidence"] == ("a",)
    assert current(db, context="home")["evidence"] == ("b",)
    for kw in ({"context": "home"}, {"episode": "meeting"}, {"scope": "shared"}, {"subject": "bob"}):
        with pytest.raises(LeaseConflict):
            db.record_transition(event("bad", at=5, known=5, previous="a", **kw), consent=True)
    assert current(db, scope="shared")["state"] == "unknown"
    assert current(db, episode="missing")["state"] == "unknown"
    assert current(db, subject="bob")["state"] == "unknown"
    # A new report without an explicit relationship remains independent,
    # even if timestamp is newer.
    db.record_transition(event("c", source="other", at=6, known=6, moods=(("sadness", 3000),)), consent=True)
    assert current(db)["state"] == "conflict"


def test_branches_conflict_and_withdrawal_never_reactivates_old_report(tmp_path):
    p = tmp_path / "affect"
    db = AffectTimeline(p)
    db.record_transition(event(), consent=True)
    for name, mood in (("b", "joy"), ("c", "anger")):
        db.record_transition(
            event(name, source=name, at=8, known=10, previous="a", moods=((mood, 8000),)), consent=True
        )
    assert current(db)["state"] == "conflict"
    assert db.withdraw("private", "alice", "person", "b", consent=True) == 1
    assert current(db)["state"] == "unknown"
    with sqlite3.connect(p) as sql:
        assert sql.execute(
            "SELECT emotions,intent,withdrawn FROM affect_transitions WHERE event_id='b'"
        ).fetchone() == (None, None, 1)
    assert db.withdraw("private", "alice", "person", "b", consent=True) == 0
    assert db.withdraw("private", "alice", "person", "c", consent=True) == 1
    assert current(AffectTimeline(p))["state"] == "unknown"
    with pytest.raises(LeaseConflict):
        db.record_transition(event("new", source="b", at=13, known=13), consent=True)
    with pytest.raises(LeaseConflict):
        db.record_transition(event("new", source="new", at=13, known=13, previous="b"), consent=True)


def test_ambiguous_time_and_candidate_transition_rejected(tmp_path):
    db = AffectTimeline(tmp_path / "affect")
    a = event(at=5, known=10)
    db.record_transition(a, consent=True)
    for b in (
        event("b", at=5, known=10, previous="a"),
        event("b", at=6, known=9, previous="a"),
        event("b", at=6, known=10, previous="absent"),
    ):
        with pytest.raises(LeaseConflict):
            db.record_transition(b, consent=True)
    with pytest.raises(ValueError):
        AffectTransition(replace(a.observation, confirmed=False), "work", "presentation")
    with pytest.raises(ValueError):
        AffectTransition(replace(a.observation, role="assistant_simulation"), "work", "presentation")


def test_kernel_contextual_guidance_is_opt_in_scoped_and_zero_model(tmp_path):
    k = create(tmp_path / "kernel")
    a = event()
    with pytest.raises(PermissionError):
        k.record_affect_transition(a, authorized=False)
    with pytest.raises(PermissionError):
        k.record_affect_transition(event(subject="bob"), authorized=True)
    k.record_affect_transition(a, authorized=True)
    args = {
        "effective_ms": 12,
        "known_ms": 12,
        "max_age_ms": 20,
        "humor_opt_in": True,
        "no_humor": True,
        "authorized": True,
    }
    assert k.contextual_guidance("work", "presentation", **args) == {
        "intent": "listen",
        "humor": False,
        "owner": "alice",
        "state": "resolved",
        "evidence": ("a",),
        "model_calls": 0,
    }
    assert k.contextual_guidance("home", "presentation", **args)["state"] == "unknown"
    assert k.guidance(**args)["intent"] == "unresolved"
    assert k.budget.snapshot()["remaining_tokens"] == 1000
    k.withdraw_affect_source("first", authorized=True)
    assert k.contextual_guidance("work", "presentation", **args)["state"] == "unknown"


def test_bounded_independent_heads_defer(tmp_path):
    db = AffectTimeline(tmp_path / "affect")
    for i in range(65):
        db.record_transition(event(f"report-{i}", source=f"source-{i}"), consent=True)
    result = current(db)
    assert result["state"] == "deferred" and not result["evidence"]


def test_minimal_context_suffix_only_for_verified_hidden_need(tmp_path):
    from agh_cgk.cognitive.dialogue import contextual_style_suffix

    k = create(tmp_path / "kernel")
    k.record_affect_transition(event(), authorized=True)
    args = {
        "effective_ms": 12,
        "known_ms": 12,
        "max_age_ms": 20,
        "humor_opt_in": False,
        "no_humor": True,
        "authorized": True,
    }
    guide = k.contextual_guidance("work", "presentation", **args)
    flags = {"current_speaker": "alice", "hidden_context_needed": True, "authorized": True}
    assert contextual_style_suffix(guide, **flags) == "只回应感受，不给方案。"
    assert contextual_style_suffix(guide, **{**flags, "hidden_context_needed": False}) == ""
    assert contextual_style_suffix(k.contextual_guidance("home", "presentation", **args), **flags) == ""
    with pytest.raises(PermissionError):
        contextual_style_suffix(guide, **{**flags, "current_speaker": "bob"})
    k.withdraw_affect_source("first", authorized=True)
    assert contextual_style_suffix(k.contextual_guidance("work", "presentation", **args), **flags) == ""
