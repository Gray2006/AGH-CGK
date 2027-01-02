from dataclasses import replace

import pytest

from agh_cgk.runtime.evaluation import FrozenCase, ObservedRun, paired_assessment


def samples(n=20):
    cases = [
        FrozenCase(f"case-{i}", "dialogue", f"input-{i}", "evidence-v1", "fixture-model-v1", "host-v1", 100, 1000)
        for i in range(n)
    ]
    a = [ObservedRun(case, "old", f"old-{i}", True, True, False, 50, 50, False) for i, case in enumerate(cases)]
    b = [ObservedRun(case, "new", f"new-{i}", True, True, False, 48, 50, False) for i, case in enumerate(cases)]
    return cases, a, b


def evaluate(cases, a, b, **kw):
    return paired_assessment(cases, a, b, baseline_policy="old", candidate_policy="new", **kw)


def test_valid_frozen_paired_review_never_promotes():
    cases, a, b = samples()
    result = evaluate(cases, a, b)
    assert result["eligible_for_review"]
    assert not result["promoted"]
    assert result["groups"][0]["new_tokens"] == 960


@pytest.mark.parametrize(
    ("field", "value", "reason"),
    [
        ("passed", False, "quality_regression"),
        ("critical_error", True, "critical_error"),
        ("evaluated", False, "independent_evaluation_missing"),
        ("accounted_tokens", None, "unknown_usage"),
        ("accounted_tokens", 101, "budget_violation"),
        ("latency_ms", 1001, "deadline_violation"),
    ],
)
def test_fails_closed(field, value, reason):
    cases, a, b = samples()
    b[-1] = replace(b[-1], **{field: value})
    assert reason in evaluate(cases, a, b)["reasons"]


def test_no_growth_with_weak_baseline():
    cases, a, b = samples()
    a = [replace(x, passed=False) for x in a]
    b = [replace(x, passed=False) for x in b]
    assert "quality_floor" in evaluate(cases, a, b)["reasons"]


def test_more_than_five_percent_growth_rejected():
    cases, a, b = samples()
    b = [replace(x, accounted_tokens=53) for x in b]
    assert "token_growth" in evaluate(cases, a, b)["reasons"]


def test_missing_repeated_training_or_changed_evidence_rejected():
    cases, a, b = samples()
    with pytest.raises(ValueError):
        evaluate(cases, a, b[:-1])
    with pytest.raises(ValueError):
        evaluate(cases, a, b, training_case_ids=[cases[0].case_id])
    with pytest.raises(ValueError):
        evaluate(cases, a, [*b, b[-1]])
    wrong = replace(b[0], case=replace(cases[0], evidence_digest="different"))
    with pytest.raises(ValueError):
        evaluate(cases, a, [wrong, *b[1:]])
    with pytest.raises(ValueError):
        evaluate(cases, a, [replace(b[0], receipt=a[0].receipt), *b[1:]])
    with pytest.raises(ValueError):
        evaluate(cases, a, [replace(b[0], cold=True), *b[1:]])


def test_insufficient_separate_groups():
    cases, a, b = samples()
    a[-1] = replace(a[-1], cold=True)
    b[-1] = replace(b[-1], cold=True)
    assert "insufficient_samples" in evaluate(cases, a, b)["reasons"]
