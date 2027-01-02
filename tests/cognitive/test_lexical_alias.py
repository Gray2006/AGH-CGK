from dataclasses import replace

import pytest
from test_kernel import create

from agh_cgk.cognitive.lexicon import LexicalAlias, ScopedLexicon, Sense
from agh_cgk.runtime.budget import LeaseConflict


def target(**changes):
    return replace(
        Sense("t", "private", "alice", "蓝页", "work-sense", "先备份旧文件", ("工作",), "confirmed", 1, 1, True),
        **changes,
    )


def link(**changes):
    return replace(
        LexicalAlias("a", "private", "alice", "LY", "蓝页", "work-sense", ("工作",), "alias-confirm", 2, 3), **changes
    )


def resolve(db, **changes):
    opts = {
        "scope": "private",
        "speaker": "alice",
        "term": "ly",
        "contexts": ("工作",),
        "effective_ms": 10,
        "known_ms": 10,
    }
    return db.resolve_with_aliases(**{**opts, **changes})


def test_alias_exact_scope_time_and_same_sense_source_revision(tmp_path):
    p = tmp_path / "lex"
    db = ScopedLexicon(p)
    db.record(target(), consent=True)
    assert db.record_alias(link(), consent=True)
    assert not db.record_alias(link(), consent=True)
    assert resolve(db, known_ms=2)["state"] == "unknown"
    assert resolve(db, contexts=())["state"] == "ambiguous"
    assert resolve(db, scope="shared")["state"] == "unknown"
    assert resolve(db, speaker="bob")["state"] == "unknown"
    assert db.resolve("private", "alice", "LY", ("工作",), effective_ms=10, known_ms=10)["state"] == "unknown"
    result = resolve(db)
    assert result["meaning"] == "先备份旧文件" and result["sources"] == ("alias-confirm", "confirmed")
    db.record(target(event_id="t2", meaning="先创建只读备份", effective_ms=5, recorded_ms=7), consent=True)
    assert resolve(ScopedLexicon(p), known_ms=6)["meaning"] == "先备份旧文件"
    assert resolve(db)["meaning"] == "先创建只读备份"


def test_alias_rejects_chain_guess_and_target_reactivation_after_withdrawal(tmp_path):
    db = ScopedLexicon(tmp_path / "lex")
    db.record(target(confirmed=False, origin="user_observation"), consent=True)
    with pytest.raises(LeaseConflict):
        db.record_alias(link(), consent=True)
    db.record(target(event_id="t-confirm"), consent=True)
    db.record_alias(link(), consent=True)
    with pytest.raises(LeaseConflict):
        db.record_alias(link(event_id="chain", alias="连写", target="LY", effective_ms=4, recorded_ms=4), consent=True)
    db.withdraw("private", "alice", "confirmed", consent=True)
    assert resolve(db)["state"] == "unknown"
    db.record(target(event_id="recreated", source="new-confirm", effective_ms=5, recorded_ms=5), consent=True)
    assert resolve(db)["state"] == "unknown"
    # Explicit new alias confirmation can authorize the newly established chain.
    db.record_alias(link(event_id="new", effective_ms=6, recorded_ms=6), consent=True)
    assert resolve(db)["meaning"] == "先备份旧文件"
    db.withdraw("private", "alice", "alias-confirm", consent=True)
    assert resolve(db)["state"] == "unknown"
    with pytest.raises(LeaseConflict):
        db.record_alias(link(event_id="third", effective_ms=8, recorded_ms=8), consent=True)


def test_alias_conflicts_and_existing_direct_meaning_precedence(tmp_path):
    db = ScopedLexicon(tmp_path / "lex")
    db.record(target(), consent=True)
    db.record(
        target(event_id="other", term="红页", sense_id="other-sense", meaning="删除草稿", source="other"), consent=True
    )
    db.record_alias(link(), consent=True)
    db.record_alias(link(event_id="a2", target="红页", target_sense="other-sense", source="other-alias"), consent=True)
    assert resolve(db)["state"] == "ambiguous"
    # Actual user confirmation of the term itself is not silently overwritten.
    db.record(
        target(event_id="direct", term="LY", sense_id="literal", meaning="另一个词", source="direct"), consent=True
    )
    assert resolve(db)["meaning"] == "另一个词"


def test_host_kernel_explicit_alias_route_zero_model_and_readonly(tmp_path):
    p = tmp_path / "kernel"
    k = create(p)
    k.record_word(target(), authorized=True)
    with pytest.raises(PermissionError):
        k.record_word_alias(link(speaker="bob"), authorized=True)
    with pytest.raises(PermissionError):
        k.record_word_alias(link(), authorized=False)
    k.record_word_alias(link(), authorized=True)
    kw = {"effective_ms": 10, "known_ms": 10, "authorized": True}
    assert k.word("LY", ("工作",), **kw).state == "unknown"
    result = k.word("LY", ("工作",), **kw, aliases=True)
    assert result.meaning == "先备份旧文件" and result.model_calls == 0
    assert k.budget.snapshot()["remaining_tokens"] == 1000
    readonly = ScopedLexicon(p.resolve(), read_only=True)
    assert resolve(readonly)["meaning"] == "先备份旧文件"
    with pytest.raises(PermissionError):
        readonly.record_alias(link(event_id="blocked"), consent=True)


def test_bounded_alias_direct_history_does_not_return_partial_fact(tmp_path):
    import sqlite3

    p = tmp_path / "lex"
    db = ScopedLexicon(p)
    db.record(target(), consent=True)
    db.record_alias(link(), consent=True)
    with sqlite3.connect(p) as sql:
        sql.executemany(
            "INSERT INTO lexicon_senses VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                (
                    f"extra-{i}",
                    "private",
                    "alice",
                    "ly",
                    "sense",
                    "guess",
                    "[]",
                    f"src-{i}",
                    1,
                    1,
                    0,
                    "user_observation",
                )
                for i in range(2049)
            ),
        )
    assert resolve(db) == {"state": "deferred", "meaning": None, "candidate_observations": 0}
