"""Distinct-n diversity metric (Li et al. 2016, arXiv:1510.03055)."""

from __future__ import annotations

from agh_cgk.skills import DiversityGate


def test_distinct_n_is_one_for_all_unique_trigrams():
    gate = DiversityGate(min_distinct_n=0.0)
    report = gate.check("one two three four five six seven eight nine ten")
    assert report.distinct_n == 1.0


def test_distinct_n_drops_for_repetitive_text():
    gate = DiversityGate()
    report = gate.check("alpha beta alpha beta alpha beta alpha beta alpha beta")
    assert report.distinct_n < 0.5
    assert "distinct_n" in report.to_dict()


def test_min_distinct_n_threshold_rejects_low_diversity():
    gate = DiversityGate(min_distinct_n=0.9)
    report = gate.check("alpha beta alpha beta alpha beta alpha beta alpha beta")
    assert report.passed is False
    assert "low_distinct_n" in report.reasons


def test_distinct_n_order_is_configurable():
    gate = DiversityGate(distinct_n_order=2)
    report = gate.check("a b c d e f g h")
    assert report.distinct_n == 1.0


def test_default_threshold_does_not_change_pass_behavior():
    gate = DiversityGate()
    report = gate.check(
        "Rayleigh scattering happens when sunlight meets air molecules; does that explain the blue sky? "
        "Shorter wavelengths scatter far more, but violet is absorbed less than blue is."
    )
    assert report.passed is True
    assert report.distinct_n > 0.8
