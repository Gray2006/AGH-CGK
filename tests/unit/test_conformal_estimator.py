"""Conformal predictive interval for token budgets (Angelopoulos & Bates 2023)."""

from __future__ import annotations

import pytest

from agh_cgk.ledger_adapter import BudgetEstimator


def _record(est: BudgetEstimator, totals: list[int]):
    for total in totals:
        est.record_usage(
            purpose="execution", model="m", task_type="t", tokens_in=total // 2, tokens_out=total - total // 2
        )


def test_conformal_interval_is_none_below_min_samples():
    est = BudgetEstimator()
    _record(est, [100, 120])
    assert est.conformal_interval(purpose="execution", model="m", task_type="t") is None
    est2 = BudgetEstimator()
    assert est2.conformal_interval(purpose="execution", model="m", task_type="t") is None


def test_conformal_interval_covers_quantile_and_uses_finite_sample_level():
    import math

    est = BudgetEstimator()
    totals = [80, 90, 100, 110, 120, 130, 140, 150, 160, 170]
    _record(est, totals)
    iv = est.conformal_interval(purpose="execution", model="m", task_type="t", alpha=0.1)
    assert iv is not None
    n = len(totals)
    assert iv["samples"] == n
    assert iv["level"] == pytest.approx(math.ceil((n + 1) * 0.9) / n)
    assert iv["lower"] <= iv["point"] <= iv["upper"]
    # the interval must actually contain the observed middle points
    covered = sum(1 for t in totals if iv["lower"] <= t <= iv["upper"])
    assert covered >= n - 2


def test_conformal_interval_rejects_invalid_alpha():
    est = BudgetEstimator()
    _record(est, [100, 110, 120])
    with pytest.raises(ValueError):
        est.conformal_interval(purpose="execution", model="m", task_type="t", alpha=0.0)
    with pytest.raises(ValueError):
        est.conformal_interval(purpose="execution", model="m", task_type="t", alpha=1.0)


def test_conformal_estimate_reserves_upper_bound_and_splits_in_out():
    est = BudgetEstimator()
    totals = [100, 110, 120, 130, 140, 150, 160]
    _record(est, totals)
    iv = est.conformal_interval(purpose="execution", model="m", task_type="t", alpha=0.05)
    e = est.conformal_estimate(purpose="execution", model="m", task_type="t", alpha=0.05)
    assert e.cold_start is False
    assert e.method.startswith("conformal")
    assert e.tokens_in + e.tokens_out == iv["upper"]
    assert e.ci_low == iv["lower"] and e.ci_high == iv["upper"]
    assert e.tokens_in >= 1 and e.tokens_out >= 1


def test_conformal_estimate_falls_back_to_history_estimate_when_cold():
    est = BudgetEstimator()
    e = est.conformal_estimate(purpose="execution", model="m", task_type="t")
    assert e.cold_start is True
    assert e.method == "history"


def test_conformal_upper_bound_adapts_to_observed_tail():
    est = BudgetEstimator()
    _record(est, [100] * 9 + [500])  # one large outlier raises the upper bound
    iv = est.conformal_interval(purpose="execution", model="m", task_type="t", alpha=0.1)
    assert iv is not None and iv["upper"] >= 300


def test_conformal_alpha_smaller_gives_wider_or_equal_interval():
    est = BudgetEstimator()
    _record(est, [80, 90, 100, 110, 120, 130, 140, 150])
    wide = est.conformal_interval(purpose="execution", model="m", task_type="t", alpha=0.05)
    narrow = est.conformal_interval(purpose="execution", model="m", task_type="t", alpha=0.3)
    assert wide is not None and narrow is not None
    assert wide["upper"] - wide["lower"] >= narrow["upper"] - narrow["lower"]
