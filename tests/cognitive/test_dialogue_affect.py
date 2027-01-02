from dataclasses import replace

import pytest

from agh_cgk.cognitive.affect_memory import AffectObservation, AffectTimeline, response_guidance
from agh_cgk.cognitive.dialogue import LexicalQuery, answer_lexical_query
from agh_cgk.cognitive.lexicon import ScopedLexicon, Sense
from agh_cgk.runtime.budget import LeaseConflict


def test_explicit_lexical_route_no_guess_or_model(tmp_path):
    db = ScopedLexicon(tmp_path / "words")
    db.record(Sense("a", "private", "user", "墨桥", "s1", "先检查文件", ("工作",), "source", 1, 1, True), consent=True)
    db.record(Sense("b", "private", "user", "墨桥", "s2", "暂停游戏", ("游戏",), "source", 1, 1, True), consent=True)
    q = LexicalQuery("private", "user", "墨桥", ("工作",), 10, 10)
    r = answer_lexical_query(db, q, authorized=True)
    assert r.meaning == "先检查文件" and r.model_calls == 0
    r = answer_lexical_query(db, replace(q, contexts=()), authorized=True)
    assert r.state == "ambiguous" and r.meaning is None and r.model_calls == 0
    assert "不确定" in r.text
    assert answer_lexical_query(db, replace(q, scope="public"), authorized=True).state == "unknown"
    with pytest.raises(PermissionError):
        answer_lexical_query(db, q, authorized=False)
    db.withdraw("private", "user", "source", consent=True)
    assert answer_lexical_query(db, q, authorized=True).state == "unknown"


def row(**changes):
    return replace(
        AffectObservation(
            "1", "private", "alice", "person", "self-report", 1, 1, (("joy", 6500), ("anxiety", 4500)), "listen", True
        ),
        **changes,
    )


def read(db, **changes):
    kw = {
        "scope": "private",
        "subject": "alice",
        "role": "person",
        "effective_ms": 10,
        "known_ms": 10,
        "max_age_ms": 10,
    }
    return db.current(**{**kw, **changes})


def test_mixed_emotions_owner_and_intent(tmp_path):
    path = tmp_path / "affect"
    db = AffectTimeline(path)
    db.record(row(), consent=True)
    db.record(
        row(
            event_id="2", subject="assistant", role="assistant_simulation", emotions=(("calm", 8000),), intent="discuss"
        ),
        consent=True,
    )
    db = AffectTimeline(path)
    state = read(db)
    assert state["emotions"] == (("anxiety", 4500), ("joy", 6500))
    assert state["subject"] == "alice" and state["role"] == "person"
    assert read(db, subject="assistant")["state"] == "unknown"
    assert read(db, scope="shared")["state"] == "unknown"
    assert response_guidance(state, speaker="alice", humor_opt_in=True) == {
        "intent": "listen",
        "humor": False,
        "owner": "alice",
    }
    simulated = read(db, subject="assistant", role="assistant_simulation")
    with pytest.raises(ValueError):
        response_guidance(simulated, speaker="alice", humor_opt_in=True)


def test_correction_time_conflict_and_withdrawal(tmp_path):
    db = AffectTimeline(tmp_path / "affect")
    a = row()
    assert db.record(a, consent=True)
    assert not db.record(a, consent=True)
    with pytest.raises(LeaseConflict):
        db.record(replace(a, intent="advice"), consent=True)
    db.record(
        row(event_id="2", effective_ms=5, recorded_ms=8, emotions=(("relief", 8000),), intent="celebrate"), consent=True
    )
    assert read(db, effective_ms=6, known_ms=6)["intent"] == "listen"
    assert read(db, effective_ms=6, known_ms=8)["intent"] == "celebrate"
    state = read(db)
    assert response_guidance(state, speaker="alice", humor_opt_in=False)["humor"] is False
    assert response_guidance(state, speaker="alice", humor_opt_in=True)["humor"] is True
    db.record(row(event_id="3", source="other", effective_ms=6, emotions=(("anger", 9000),)), consent=True)
    assert read(db)["state"] == "conflict"
    db.withdraw("private", "alice", "person", "other", consent=True)
    assert read(db)["state"] == "resolved"
    db.withdraw("private", "alice", "person", "self-report", consent=True)
    assert read(db)["state"] == "unknown"
    with pytest.raises(LeaseConflict):
        db.record(row(event_id="late"), consent=True)


def test_candidate_is_not_feeling_and_expiry(tmp_path):
    db = AffectTimeline(tmp_path / "affect")
    with pytest.raises(PermissionError):
        db.record(row(), consent=False)
    db.record(row(confirmed=False), consent=True)
    assert read(db)["state"] == "unknown"
    db.record(row(event_id="2", confirmed=True), consent=True)
    assert read(db, max_age_ms=3)["state"] == "unknown"
    with pytest.raises(ValueError):
        row(emotions=(("raw user story", 5000),))


def test_role_hint_without_extra_model_or_raw_content():
    from agh_cgk.cognitive.dialogue import DialogueFrame, check_draft_contract, compact_dialogue_hint

    frame = DialogueFrame("reply", "assistant", "user", "listen", "user")
    assert "不主动列建议" in compact_dialogue_hint(frame, authorized=True)
    assert compact_dialogue_hint(DialogueFrame("reply", "assistant", "user"), authorized=True) == ""
    draft = DialogueFrame(
        "draft", "user", "friend", expected_phrases=("木片书签",), incompatible_phrases=("送你一本书",)
    )
    assert "用户指定的发言者" in compact_dialogue_hint(draft, authorized=True)
    assert check_draft_contract(draft, "这枚木片书签送给你", authorized=True)["eligible"]
    assert not check_draft_contract(draft, "送你一本书", authorized=True)["eligible"]
    assert not check_draft_contract(draft, "这枚木片书签送给你", authorized=True)["semantic_or_naturalness_verified"]


def test_no_humor_override_even_at_celebration(tmp_path):
    db = AffectTimeline(tmp_path / "affect")
    db.record(row(intent="celebrate"), consent=True)
    state = read(db)
    assert response_guidance(state, speaker="alice", humor_opt_in=True)["humor"]
    assert not response_guidance(state, speaker="alice", humor_opt_in=True, no_humor=True)["humor"]


def test_host_hint_is_not_duplicate_and_agenda_repair_is_scoped():
    from agh_cgk.cognitive.dialogue import DialogueFrame, host_dialogue_hint, remove_unconfirmed_agenda

    frame = DialogueFrame("reply", "assistant", "person", "listen", "person")
    assert host_dialogue_hint(frame, authorized=True, hidden_context_needed=False) == ""
    assert host_dialogue_hint(frame, authorized=True, hidden_context_needed=True)
    text = "大家好，欢迎来到例会。今天我们将讨论团队进展和下一步计划。"
    unchanged = remove_unconfirmed_agenda(text, authorized=True, no_agenda_supplied=False)
    assert unchanged["text"] == text
    fixed = remove_unconfirmed_agenda(text, authorized=True, no_agenda_supplied=True)
    assert fixed == {"text": "大家好，欢迎来到例会。", "removed": 1, "withheld": False}
    assert remove_unconfirmed_agenda("今天我们将讨论团队进展。", authorized=True, no_agenda_supplied=True)["withheld"]
