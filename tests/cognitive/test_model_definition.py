import sqlite3
from dataclasses import replace

import pytest
from test_kernel import create

from agh_cgk.cognitive.model_definition import Citation, DirectExample, ModelMeaning
from agh_cgk.runtime.budget import LeaseConflict


def examples():
    texts = ("蓝舟时要先核对资料再继续。", "我说蓝舟就是检查资料。", "蓝舟完成前核对材料。")
    return tuple(
        DirectExample(f"s{i}", "private", "alice", text, ("工作",), i + 1, i + 1, "direct-user")
        for i, text in enumerate(texts)
    )


def candidate(examples):
    return ModelMeaning(
        "p",
        "private",
        "alice",
        "蓝舟",
        ("工作",),
        "核对资料",
        "model-receipt",
        tuple(Citation(x.source, x.text) for x in examples),
    )


def test_model_proposal_is_quarantined_reviewed_and_revoked(tmp_path):
    p = tmp_path / "kernel"
    k = create(p)
    rows = examples()
    candidate_ = candidate(rows)
    kw = {"effective_ms": 10, "known_ms": 10, "authorized": True}
    assert k.retain_model_definition(candidate_, rows, **kw)
    assert not k.retain_model_definition(candidate_, rows, **kw)
    k = create(p)
    got = k.model_definition("p", authorized=True)
    assert got["meaning"] == "核对资料" and got["state"] == "pending" and not got["confirmed"]
    assert k.word("蓝舟", ("工作",), **kw).state == "unknown"
    assert k.propose_word("蓝舟", ("工作",), **kw)["state"] == "insufficient"
    with pytest.raises(PermissionError):
        k.review_model_definition("p", accepted=True, receipt="review", independent=False, authorized=True)
    with pytest.raises(LeaseConflict):
        k.review_model_definition("p", accepted=True, receipt="model-receipt", independent=True, authorized=True)
    assert k.review_model_definition("p", accepted=True, receipt="independent", independent=True, authorized=True)
    assert not k.review_model_definition("p", accepted=True, receipt="independent", independent=True, authorized=True)
    assert k.model_definition("p", authorized=True)["state"] == "reviewed"
    assert k.word("蓝舟", ("工作",), **kw).state == "unknown"
    with sqlite3.connect(p) as db:
        assert db.execute("SELECT COUNT(*) FROM lexicon_senses").fetchone() == (0,)
        assert db.execute("SELECT count(*) FROM lexical_model_sources").fetchone() == (3,)
        assert all(x.text.encode() not in p.read_bytes() for x in rows)
    k.withdraw_word_source("s0", authorized=True)
    got = k.model_definition("p", authorized=True)
    assert got["state"] == "revoked" and got["meaning"] is None and got["review_receipt"] is None
    with pytest.raises(LeaseConflict):
        k.retain_model_definition(candidate_, rows, **kw)
    with pytest.raises(LeaseConflict):
        k.review_model_definition("p", accepted=True, receipt="fresh", independent=True, authorized=True)
    assert k.budget.snapshot()["remaining_tokens"] == 1000


def test_model_citation_scope_time_unique_exact_source(tmp_path):
    k = create(tmp_path / "kernel")
    rows = examples()
    p = candidate(rows)
    kw = {"effective_ms": 10, "known_ms": 10, "authorized": True}
    for altered in (
        (replace(rows[0], speaker="bob"), *rows[1:]),
        (replace(rows[0], scope="group"), *rows[1:]),
        (replace(rows[0], recorded_ms=11), *rows[1:]),
        (replace(rows[0], contexts=("学习",)), *rows[1:]),
        (replace(rows[0], text=rows[0].text * 2), *rows[1:]),
        (replace(rows[0], text="没有对应引用"), *rows[1:]),
    ):
        with pytest.raises(LeaseConflict):
            k.retain_model_definition(p, altered, **kw)
    with pytest.raises(ValueError):
        replace(rows[0], source_kind="quote")
    with pytest.raises(ValueError):
        replace(p, citations=(p.citations[0],) * 3)
    with pytest.raises(PermissionError):
        k.retain_model_definition(replace(p, speaker="bob"), rows, **kw)
    with pytest.raises(PermissionError):
        k.retain_model_definition(p, rows, **{**kw, "authorized": False})
    assert k.model_definition("p", authorized=True) is None


def test_model_receipts_do_not_reuse_review_as_generator(tmp_path):
    k = create(tmp_path / "kernel")
    rows = examples()
    p = candidate(rows)
    kw = {"effective_ms": 10, "known_ms": 10, "authorized": True}
    k.retain_model_definition(p, rows, **kw)
    k.retain_model_definition(replace(p, proposal_id="other", model_receipt="other-model"), rows, **kw)
    with pytest.raises(LeaseConflict):
        k.review_model_definition("p", accepted=False, receipt="other-model", independent=True, authorized=True)
    k.review_model_definition("p", accepted=False, receipt="reviewed", independent=True, authorized=True)
    with pytest.raises(LeaseConflict):
        k.retain_model_definition(replace(p, proposal_id="third", model_receipt="reviewed"), rows, **kw)
    assert k.model_definition("p", authorized=True)["state"] == "rejected"
