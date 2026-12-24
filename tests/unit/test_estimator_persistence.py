"""Estimator persistence and recovery tests."""

from __future__ import annotations

from agh_cgk.ledger_adapter import BudgetEstimator


def test_estimator_save_load_roundtrip(tmp_path):
    est = BudgetEstimator()
    est.record_usage(purpose="execution", model="m", task_type="t", tokens_in=100, tokens_out=30)
    est.record_usage(purpose="execution", model="m", task_type="t", tokens_in=120, tokens_out=40)
    path = tmp_path / "estimator.json"
    est.save(str(path))
    loaded = BudgetEstimator.load(str(path))
    assert loaded.samples("execution", "m", "t") == 2
    before = est.estimate(purpose="execution", model="m", task_type="t")
    after = loaded.estimate(purpose="execution", model="m", task_type="t")
    assert before.tokens_in == after.tokens_in
    assert before.tokens_out == after.tokens_out
    assert before.ci_low == after.ci_low


def test_missing_estimator_file_falls_back_to_cold_start(tmp_path):
    loaded = BudgetEstimator.load(str(tmp_path / "nope.json"))
    e = loaded.estimate(purpose="exploration")
    assert e.cold_start is True
