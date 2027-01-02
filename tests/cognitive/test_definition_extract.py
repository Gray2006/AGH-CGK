import sqlite3

import pytest
from test_kernel import create

from agh_cgk.cognitive.definition_extract import explicit_definition_observation


def test_direct_literal_repeated_candidate_survives_restart_without_model(tmp_path):
    p = tmp_path / "kernel"
    k = create(p)
    samples = [
        "在“工作”里，我说的“星槽”指的是“先备份再修改”。",
        "在「工作」中，我用「星槽」表示「先备份再修改」。",
        "在“工作”中，我用“星槽”表示“先备份再修改”。",
    ]
    times = (1, 86400001, 172800001)
    for i, (text, at) in enumerate(zip(samples, times, strict=True)):
        result = k.consider_definition(
            text,
            ("工作",),
            source=f"src-{i}",
            event_id=f"event-{i}",
            effective_ms=at,
            known_ms=at,
            source_kind="direct-user",
            mode="conversation",
            authorized=True,
        )
        assert result == {"state": "unconfirmed_observation", "stored": True, "term": "星槽", "model_calls": 0}
    k = create(p)
    kwargs = {"effective_ms": times[-1], "known_ms": times[-1], "authorized": True}
    proposal = k.propose_word("星槽", ("工作",), **kwargs)
    assert proposal["state"] == "candidate" and proposal["meaning"] == "先备份再修改"
    assert proposal["requires_confirmation"] and not proposal["confirmed"]
    assert k.word("星槽", ("工作",), **kwargs).state == "unknown"
    assert k.budget.snapshot()["remaining_tokens"] == 1000
    with sqlite3.connect(p) as db:
        assert db.execute("SELECT COUNT(*) FROM lexicon_senses WHERE confirmed=0").fetchone() == (3,)
        assert all("在“工作”" not in r[0] for r in db.execute("SELECT meaning FROM lexicon_senses"))
    k.withdraw_word_source("src-0", authorized=True)
    assert k.propose_word("星槽", ("工作",), **kwargs)["state"] == "insufficient"


def test_non_direct_unsupported_or_context_mismatch_do_not_write(tmp_path):
    k = create(tmp_path / "kernel")
    text = "在“工作”里，我说的“星槽”指的是“先备份再修改”。"
    common = {
        "source": "s",
        "event_id": "e",
        "effective_ms": 1,
        "known_ms": 1,
        "source_kind": "direct-user",
        "mode": "conversation",
        "authorized": True,
    }
    for v, context, changes in [
        (text, ("工作",), {"source_kind": "quote"}),
        (text, ("工作",), {"mode": "draft"}),
        (text, ("学习",), {}),
        ("他告诉我：" + text, ("工作",), {}),
        ("示例：" + text, ("工作",), {}),
        (text + " 然后我想说别的", ("工作",), {}),
        ("在“工作”里，我说的“星槽”不是“先备份再修改”。", ("工作",), {}),
    ]:
        assert k.consider_definition(v, context, **{**common, **changes})["state"] == "not_applicable"
    assert not k.status()["modules"]
    with pytest.raises(PermissionError):
        k.consider_definition(text, ("工作",), **{**common, "authorized": False})


def test_independent_sources_and_conflicting_literal_observation(tmp_path):
    k = create(tmp_path / "kernel")
    text = "在“工作”里，我说的“星槽”指的是“先备份再修改”。"
    for i in range(3):
        k.consider_definition(
            text,
            ("工作",),
            source="same",
            event_id=f"e{i}",
            effective_ms=i + 1,
            known_ms=i + 1,
            source_kind="direct-user",
            mode="conversation",
            authorized=True,
        )
    assert (
        k.propose_word("星槽", ("工作",), effective_ms=10, known_ms=10, minimum_span_ms=0, authorized=True)["state"]
        == "insufficient"
    )
    other = text.replace("先备份再修改", "直接覆盖")
    k.consider_definition(
        other,
        ("工作",),
        source="other",
        event_id="conflict",
        effective_ms=4,
        known_ms=4,
        source_kind="direct-user",
        mode="conversation",
        authorized=True,
    )
    assert (
        k.propose_word("星槽", ("工作",), effective_ms=10, known_ms=10, minimum_span_ms=0, authorized=True)["state"]
        == "conflict"
    )
    r = explicit_definition_observation(
        text,
        scope="private",
        speaker="alice",
        contexts=("工作",),
        source="different",
        event_id="new",
        effective_ms=5,
        known_ms=5,
        source_kind="direct-user",
        mode="conversation",
        authorized=True,
    )
    assert r is not None and not r.confirmed and r.origin == "user_observation"
