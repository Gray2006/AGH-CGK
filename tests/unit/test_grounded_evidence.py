import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "docs/evaluation"


def test_retrieval_evidence_keeps_confirmation_separate():
    rows = [
        json.loads(line) for line in (EVIDENCE / "everyday-held-out.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    assert len(rows) == 24
    assert [r["query"] for r in rows[:12]] == [r["query"] for r in rows[12:]]
    for index, row in enumerate(rows):
        assert row["day"] == 60 + index % 12 and row["bge"] == (index >= 12)
        if row["expected"] is None:
            assert row["status"] == "missing"
        elif row["status"] == "confirm":
            assert row["expected"] in row["text"] and row["text"].endswith("？")
        else:
            assert row["correct"] == (row["expected"] in row["text"])
    assert [r["status"] for r in rows[12:20]].count("recalled") == 4
    assert [r["status"] for r in rows[12:20]].count("confirm") == 3


def test_blind_order_and_incomplete_votes(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "examples"))
    from blind_grounded import cards, tally

    a = [{"day": 0, "query": "一", "reply": "甲"}, {"day": 10, "query": "二", "reply": "乙"}]
    b = [{**row, "reply": "新" + row["reply"]} for row in a]
    views = list(cards(a, b, "BA"))
    assert views[0] == {"day": 0, "query": "一", "A": "甲", "B": "新甲"}
    assert views[1]["A"] == "新乙"
    reviews = [{"day": i * 10, "evidence": "tie", "fit": "A", "flow": "both_poor", "reason": "对比"} for i in range(2)]
    assert tally(reviews, "BA") == {
        "evidence": {"tie": 2},
        "fit": {"base": 1, "candidate": 1},
        "flow": {"both_poor": 2},
    }
    with pytest.raises(ValueError):
        tally(reviews[:1], "BA")
    with pytest.raises(ValueError):
        list(cards(a, b[::-1], "AB"))


def test_prevents_telemetry_before_inference_setup(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT / "examples"))
    from local_notes import encoder

    events = []
    runtime = SimpleNamespace(
        disable_telemetry_events=lambda: events.append("off"),
        InferenceSession=lambda *a, **kw: events.append("session"),
    )
    monkeypatch.setitem(sys.modules, "onnxruntime", runtime)
    monkeypatch.setitem(
        sys.modules, "tokenizers", SimpleNamespace(Tokenizer=SimpleNamespace(from_file=lambda path: None))
    )
    monkeypatch.setitem(sys.modules, "numpy", SimpleNamespace())
    encoder(tmp_path)
    assert events == ["off", "session"]


def test_archived_runs_are_aligned_and_not_self_rated(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / "examples"))
    from blind_grounded import read, tally
    from inspect_grounded import summarize

    for group in ("base", "candidate"):
        assert len(read(group)) == 8
        rows = [
            json.loads(line)
            for line in (EVIDENCE / f"grounded-35b-{group}.jsonl").read_text(encoding="utf-8").splitlines()
        ]
        stats = summarize(rows)
        assert stats["recall_calls"] == (5 if group == "base" else 0)
        if group == "candidate":
            assert stats["positive_fact_mentions"] == 4
            assert [r["note"] for r in rows if r["recall"]] == ["recalled"] * 4 + ["missing"]
    order = (EVIDENCE / "grounded-35b-order.txt").read_text(encoding="utf-8").strip()
    ratings = json.loads((EVIDENCE / "grounded-35b-review.json").read_text(encoding="utf-8"))
    assert tally(ratings, order)["evidence"] == {"tie": 2, "base": 3, "both_poor": 2, "candidate": 1}
