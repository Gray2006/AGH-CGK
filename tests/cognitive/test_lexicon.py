from dataclasses import replace

import pytest

from agh_cgk.cognitive.lexicon import ScopedLexicon, Sense
from agh_cgk.runtime.budget import LeaseConflict


def record(
    db,
    i,
    meaning,
    tags,
    *,
    scope="private",
    speaker="person-a",
    source="user-declaration",
    sense="s",
    effective=1,
    recorded=1,
    confirmed=True,
):
    return db.record(
        Sense(i, scope, speaker, "没电了", sense, meaning, tags, source, effective, recorded, confirmed), consent=True
    )


def test_person_specific_context_and_restart(tmp_path):
    path = tmp_path / "lex"
    db = ScopedLexicon(path)
    record(db, "a", "精力耗尽", ("工作",), sense="energy")
    record(db, "b", "电池没电", ("维修",), sense="battery")
    db = ScopedLexicon(path)

    def read(tags, scope="private", speaker="person-a"):
        return db.resolve(scope, speaker, "没电了", tags, effective_ms=10, known_ms=10)

    assert read(("工作",))["meaning"] == "精力耗尽"
    assert read(("维修",))["meaning"] == "电池没电"
    assert read(())["state"] == "ambiguous"
    assert read(("工作", "维修"))["state"] == "ambiguous"
    assert read(("工作",), scope="group")["state"] == "unknown"
    assert read(("工作",), speaker="person-b")["state"] == "unknown"


def test_candidate_frequency_not_confirmation(tmp_path):
    db = ScopedLexicon(tmp_path / "lex")
    for i in range(5):
        record(db, str(i), "暂定含义", ("工作",), effective=i, confirmed=False)
    read = db.resolve("private", "person-a", "没电了", ("工作",), effective_ms=10, known_ms=10)
    assert read == {"state": "unknown", "meaning": None, "candidate_observations": 5}
    record(db, "confirmed", "精力耗尽", ("工作",), effective=5)
    assert db.resolve("private", "person-a", "没电了", ("工作",), effective_ms=10, known_ms=10)["meaning"] == "精力耗尽"


def test_correction_effective_and_recorded_time(tmp_path):
    db = ScopedLexicon(tmp_path / "lex")
    record(db, "a", "最初含义", ("工作",))
    record(db, "b", "新含义", ("工作",), effective=5, recorded=7)

    def get(e, k):
        return db.resolve("private", "person-a", "没电了", ("工作",), effective_ms=e, known_ms=k)

    assert get(4, 10)["meaning"] == "最初含义"
    assert get(6, 6)["meaning"] == "最初含义"
    assert get(6, 7)["meaning"] == "新含义"
    # Other sources do not get overwritten by the correction.
    record(db, "c", "冲突含义", ("工作",), source="other", effective=6)
    assert get(10, 10)["state"] == "ambiguous"


def test_withdrawal_no_revival_and_consent(tmp_path):
    db = ScopedLexicon(tmp_path / "lex")
    event = Sense("a", "p", "s", "梗", "sense", "含义", (), "source", 1, 1, True)
    with pytest.raises(PermissionError):
        db.record(event, consent=False)
    assert db.record(event, consent=True)
    assert not db.record(event, consent=True)
    with pytest.raises(LeaseConflict):
        db.record(replace(event, meaning="另一个"), consent=True)
    assert db.withdraw("p", "s", "source", consent=True) == 1
    assert db.resolve("p", "s", "梗", (), effective_ms=10, known_ms=10)["state"] == "unknown"
    with pytest.raises(LeaseConflict):
        db.record(replace(event, event_id="new", effective_ms=2), consent=True)


def test_term_normalization_keeps_punctuation_and_other_scope(tmp_path):
    db = ScopedLexicon(tmp_path / "lex")
    a = Sense("a", "p", "A", "C++", "language", "编程语言", (), "s", 1, 1, True)
    db.record(a, consent=True)
    assert db.resolve("p", "A", "c++", (), effective_ms=2, known_ms=2)["meaning"] == "编程语言"
    assert db.resolve("p", "A", "C", (), effective_ms=2, known_ms=2)["state"] == "unknown"
    b = replace(a, event_id="b", speaker="B", meaning="其他含义")
    db.record(b, consent=True)
    db.withdraw("p", "A", "s", consent=True)
    assert db.resolve("p", "B", "C++", (), effective_ms=2, known_ms=2)["meaning"] == "其他含义"


def test_quotes_and_imported_samples_do_not_confirm_or_leak(tmp_path):
    from agh_cgk.cognitive.dialogue import LexicalQuery, lexical_context

    db = ScopedLexicon(tmp_path / "lex")
    for origin in ("assistant_quote", "imported_example"):
        for i in range(3):
            ev = Sense(
                f"{origin}-{i}", "p", "A", "云梯", "idea", "准备开始", (), f"source-{origin}", i, i, False, origin
            )
            db.record(ev, consent=True)
            with pytest.raises(ValueError):
                replace(ev, event_id="bad", confirmed=True)
    q = LexicalQuery("p", "A", "云梯", (), 10, 10)
    assert lexical_context(db, q, authorized=True) is None
    ev = Sense("confirmed", "p", "A", "云梯", "idea", "准备开始", (), "s", 5, 5, True, "user_confirmation")
    db.record(ev, consent=True)
    assert lexical_context(db, q, authorized=True)["meaning"] == "准备开始"
    assert lexical_context(db, replace(q, scope="other-project"), authorized=True) is None
    assert lexical_context(db, replace(q, speaker="B"), authorized=True) is None
