import json

import pytest

from agh_cgk.insights.dialogue_cases import CaseRule, assess_cases
from agh_cgk.insights.dialogue_compare import DialogueRun


def run(reply="我听着。", query="我只想倾诉。", calls=1):
    rows = [
        {
            "turn": 1,
            "session": 1,
            "query": query,
            "reply": reply,
            "model_calls": calls,
            "input_tokens": 10 if calls else 0,
            "output_tokens": 4 if calls else 0,
        }
    ]
    summary = {"turns": 1, "sessions": 1, **{k: rows[0][k] for k in ("model_calls", "input_tokens", "output_tokens")}}
    return DialogueRun.from_lines([json.dumps(r, ensure_ascii=False) for r in [*rows, summary]])


def test_literal_case_constraint_and_no_human_rating():
    cases = (CaseRule(1, "listen", "我只想倾诉。", required_groups=(("听着", "你说"),), forbidden=("建议你",)),)
    result = assess_cases(run(), cases)
    assert result["passed_cases"] == 1
    assert result["human_quality"] == "unassessed"
    assert assess_cases(run("建议你先解决问题。"), cases)["cases"][0]["failed_checks"] == [
        "required_group_1",
        "forbidden_literal",
    ]


def test_query_mismatch_does_not_get_a_score():
    with pytest.raises(ValueError, match="input mismatch"):
        assess_cases(run(), (CaseRule(1, "different", "不同问题", forbidden=("猜",)),))


def test_missing_cases_require_explicit_subset():
    cases = (
        CaseRule(1, "first", "我只想倾诉。", required_groups=(("听着",),)),
        CaseRule(3, "third", "另一个问题", forbidden=("猜",)),
    )
    with pytest.raises(ValueError, match="missing"):
        assess_cases(run(), cases)
    result = assess_cases(run(), cases, allow_subset=True)
    assert result["covered_cases"] == 1 and result["total_cases"] == 2
    assert result["missing_cases"] == ["third"]


def test_exact_response_and_zero_calls():
    case = CaseRule(1, "exact", "重复", exact_reply="上午9点。", zero_calls=True)
    assert assess_cases(run("上午9点。", "重复", 0), (case,))["passed_cases"] == 1
    assert assess_cases(run("上午10点。", "重复", 1), (case,))["cases"][0]["failed_checks"] == [
        "exact_reply",
        "zero_call",
    ]


def test_rule_bounds_and_duplicates():
    with pytest.raises(ValueError):
        CaseRule(1, "raw", "问")
    with pytest.raises(ValueError):
        CaseRule(1, "raw", "问", required_groups=(("",),))
    with pytest.raises(ValueError):
        CaseRule(1, "untrusted arbitrary label", "问", forbidden=("a",))
    c = CaseRule(1, "listen", "我只想倾诉。", forbidden=("建议",))
    with pytest.raises(ValueError, match="unique"):
        assess_cases(run(), (c, c))
