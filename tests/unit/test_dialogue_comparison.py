"""Evaluation evidence must be complete, aligned and explicit about its limits."""

import json

import pytest

from agh_cgk.insights.dialogue_compare import DialogueRun, compare_runs


def turns():
    return [
        {
            "turn": 1,
            "session": 1,
            "query": "我很紧张。",
            "reply": "我听着。",
            "model_calls": 1,
            "input_tokens": 15,
            "output_tokens": 5,
            "warnings": [],
            "revision": "none",
        },
        {
            "turn": 2,
            "session": 1,
            "query": "请原样重复：上午9点。",
            "reply": "上午9点。",
            "model_calls": 0,
            "input_tokens": 0,
            "output_tokens": 0,
            "revision": "literal_repetition",
        },
        {
            "turn": 3,
            "session": 2,
            "query": "我有些焦虑。",
            "reply": "听起来有点难受。",
            "model_calls": 1,
            "input_tokens": 30,
            "output_tokens": 10,
            "warnings": ["generic_reassurance"],
            "semantic": {"remaining": True},
        },
    ]


def logs(rows):
    summary = {
        "turns": len(rows),
        "sessions": rows[-1]["session"],
        **{k: sum(row[k] for row in rows) for k in ("model_calls", "input_tokens", "output_tokens")},
    }
    return [json.dumps(row, ensure_ascii=False) for row in [*rows, summary]]


def test_aligned_comparison_and_literal_cost_gate():
    a = DialogueRun.from_lines(logs(turns()))
    rows = turns()
    rows[-1].update(input_tokens=20, output_tokens=8, warnings=[], semantic={"remaining": False})
    b = DialogueRun.from_lines(logs(rows))
    result = compare_runs(a, b, comparison_scope="same-model")
    assert result["baseline"]["total_tokens"] == 60
    assert result["candidate"]["total_tokens"] == 48
    assert result["token_change_percent"] == -20
    assert result["cost_gate"]["passed"] and result["literal_control_gate"]["passed"]
    assert result["human_quality"] == "unassessed"


def test_reject_unaligned_query_even_when_counts_match():
    a = DialogueRun.from_lines(logs(turns()))
    rows = turns()
    rows[-1]["query"] = "不相关话题"
    with pytest.raises(ValueError, match="not aligned"):
        compare_runs(a, DialogueRun.from_lines(logs(rows)))


def test_partial_or_inconsistent_summary_rejected():
    lines = logs(turns())
    with pytest.raises(ValueError):
        DialogueRun.from_lines(lines[:-1])
    summary = json.loads(lines[-1])
    summary["input_tokens"] += 1
    lines[-1] = json.dumps(summary)
    with pytest.raises(ValueError, match="summary Tokens"):
        DialogueRun.from_lines(lines)


def test_invalid_order_or_zero_call_tokens_rejected():
    rows = turns()
    rows[1]["turn"] = 3
    with pytest.raises(ValueError, match="contiguous"):
        DialogueRun.from_lines(logs(rows))
    rows = turns()
    rows[1]["input_tokens"] = 1
    with pytest.raises(ValueError, match="zero-call"):
        DialogueRun.from_lines(logs(rows))


def test_literal_regression_does_not_pass_even_with_zero_extra_cost():
    a = DialogueRun.from_lines(logs(turns()))
    rows = turns()
    rows[1]["reply"] = "上午10点。"
    result = compare_runs(a, DialogueRun.from_lines(logs(rows)))
    assert result["cost_gate"]["passed"]
    assert result["literal_control_gate"]["changed_turns"] == [2]
    assert not result["literal_control_gate"]["passed"]


def test_extra_calls_and_cost_regression_are_separate():
    a = DialogueRun.from_lines(logs(turns()))
    rows = turns()
    rows[-1].update(model_calls=2, input_tokens=50)
    result = compare_runs(a, DialogueRun.from_lines(logs(rows)))
    assert result["model_call_delta"] == 1
    assert not result["cost_gate"]["passed"]
    assert not result["cost_gate"]["calls_within_limit"]


def test_unverified_scope_and_invalid_limits():
    a = DialogueRun.from_lines(logs(turns()))
    assert compare_runs(a, a)["comparison_scope"] == "unverified"
    with pytest.raises(ValueError):
        compare_runs(a, a, max_token_ratio=float("nan"))
    with pytest.raises(ValueError):
        compare_runs(a, a, max_extra_calls=True)
    with pytest.raises(ValueError):
        compare_runs(a, a, comparison_scope="unknown")
