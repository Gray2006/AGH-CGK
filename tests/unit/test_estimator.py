"""Budget estimator: cold start, history buckets, conservative reserve, calibration."""

from __future__ import annotations

from agh_cgk.ledger_adapter import BudgetEstimator


def test_cold_start_falls_back_to_static_defaults():
    est = BudgetEstimator()
    e = est.estimate(purpose="exploration", model="m", task_type="t")
    assert e.cold_start is True
    assert e.samples == 0
    assert e.tokens_in > 0 and e.tokens_out > 0
    assert e.ci_low <= e.total_tokens <= e.ci_high


def test_cold_start_unknown_purpose_uses_generic_default():
    e = BudgetEstimator().estimate(purpose="weird")
    assert e.cold_start is True and e.total_tokens > 0


def test_history_bucket_uses_conservative_quantile():
    est = BudgetEstimator()
    for i in range(10):
        est.record_usage(purpose="execution", model="m", task_type="t", tokens_in=100 + i * 10, tokens_out=50 + i)
    e = est.estimate(purpose="execution", model="m", task_type="t")
    assert e.cold_start is False
    assert e.samples == 10
    # p90 of observed input tokens: 190 or thereabout; must not be the mean
    assert e.tokens_in >= 150
    assert e.tokens_in <= 200
    # buckets are isolated by (purpose, model, task_type)
    other = est.estimate(purpose="execution", model="m", task_type="other")
    assert other.cold_start is True


def test_small_sample_reserves_max_observed():
    est = BudgetEstimator()
    est.record_usage(purpose="execution", model="m", task_type="t", tokens_in=100, tokens_out=30)
    est.record_usage(purpose="execution", model="m", task_type="t", tokens_in=300, tokens_out=60)
    e = est.estimate(purpose="execution", model="m", task_type="t")
    assert e.tokens_in == 300 and e.tokens_out == 60


def test_calibration_records_deviation_and_median():
    est = BudgetEstimator()
    est.record_usage(purpose="execution", model="m", task_type="t", tokens_in=100, tokens_out=50)
    rec = est.calibrate(purpose="execution", model="m", task_type="t", estimated_tokens=200, actual_tokens=150)
    assert rec.actual_tokens == 150
    assert rec.deviation == (150 - 200) / 150
    assert rec.samples_after == 1
    est.calibrate(purpose="execution", model="m", task_type="t", estimated_tokens=100, actual_tokens=101)
    assert 0.0 <= est.median_abs_deviation() < 0.4
    assert len(est.calibrations()) == 2


def test_estimate_budget_vector_uses_tokens_and_price():
    e = BudgetEstimator().estimate(purpose="rendering")
    v = e.budget_vector(usd_per_1k=0.002, wall_ms=500)
    assert v.compute_units == float(e.total_tokens)
    assert v.wall_ms == 500
    assert v.usd > 0


def test_estimator_never_changes_caps_or_budget():
    est = BudgetEstimator()
    est.record_usage(purpose="exploration", model="m", task_type="t", tokens_in=1, tokens_out=1)
    est.calibrate(purpose="exploration", model="m", task_type="t", estimated_tokens=500, actual_tokens=10)
    e = est.estimate(purpose="exploration", model="m", task_type="t")
    assert e.samples == 1
    # only observations feed the estimate; no budget side effects exist on the estimator
    assert not hasattr(est, "budget")
