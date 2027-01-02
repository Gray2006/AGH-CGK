from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from agh_cgk.user_relation import quality, rust_quality


@pytest.mark.parametrize("extension", [None, SimpleNamespace(API_VERSION=0), SimpleNamespace(API_VERSION=1)])
def test_optional_extension(monkeypatch, extension):
    monkeypatch.setattr(rust_quality, "_native", extension)
    assert not rust_quality.available()
    checker = rust_quality.RustQualityChecker()
    assert checker._metrics() == quality.DialogueQualityChecker._metrics()


def test_instance_isolation_and_recovery(monkeypatch):
    echo = Mock(side_effect=ValueError)
    overlap = Mock(side_effect=OverflowError)
    stub = SimpleNamespace(API_VERSION=1, echo_score=echo, history_score=overlap)
    monkeypatch.setattr(rust_quality, "_native", stub)
    assert rust_quality.available()
    base = quality.DialogueQualityChecker()
    candidate = rust_quality.RustQualityChecker()
    args = {"query": "输入为什么为空", "reply": "先确认输入，再重试。"}
    expected = base.check(**args)
    assert not echo.called and not overlap.called
    assert candidate.check(**args) == expected
    assert echo.called and overlap.called
    assert candidate.repeats(args["reply"]) == base.repeats(args["reply"])


def test_installed_metrics(monkeypatch):
    if not rust_quality.available():
        pytest.skip("optional Rust extension not installed")
    native = rust_quality._native
    echo = Mock(wraps=native.echo_score)
    overlap = Mock(wraps=native.history_score)
    monkeypatch.setattr(native, "echo_score", echo)
    monkeypatch.setattr(native, "history_score", overlap)
    base = quality.DialogueQualityChecker()
    candidate = rust_quality.RustQualityChecker()
    for i, text in enumerate(["😃", "你好你好", "你好你好", "x" * 97, "İΣΣ", "多轮回复测试" * 100, "末尾"]):
        args = {"query": text, "reply": text[::-1], "remember": i != 3}
        assert candidate.check(**args) == base.check(**args)
        assert candidate.repeats(text) == base.repeats(text)
    assert echo.call_count == 7 and overlap.call_count >= 7


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -0.01, 1.01, None, True])
def test_invalid_native_score_uses_reference(monkeypatch, value):
    stub = SimpleNamespace(API_VERSION=1, echo_score=Mock(return_value=value), history_score=Mock(return_value=value))
    monkeypatch.setattr(rust_quality, "_native", stub)
    base = quality.DialogueQualityChecker()
    check = rust_quality.RustQualityChecker()
    for reply in ("我来复查输入", "复查输入"):
        assert check.check(query="输入", reply=reply) == base.check(query="输入", reply=reply)


def test_distinct_pairs_reset_between_replies():
    native = pytest.importorskip("cgk_metrics")
    assert native.history_score("abcd", ["ababab", "bcbc", "cdcd"]) == 1 / 3
    assert native.history_score("甲乙丙", ["甲乙", "甲 乙丙", "丙"]) == 1
    assert native.history_score("abcd", ["abcd", "ab", "bc", "cd"]) == 1 / 3


def test_diversity_promotion_metrics_and_fallback(monkeypatch):
    from agh_cgk.skills import DiversityGate

    native = pytest.importorskip("cgk_metrics")
    measure = Mock(wraps=native.diversity_counts)
    monkeypatch.setattr(native, "diversity_counts", measure)
    text = "why 也 and why? 语言 多样性 although but 中文"
    for order in (1, 2, 3, 5, 32):
        gate = DiversityGate(rust_preview=True, distinct_n_order=order)
        expected = DiversityGate(distinct_n_order=order).check(text)
        assert gate.check(text) == expected
        assert gate.check(text) == expected
    assert measure.call_count == 5
    monkeypatch.setattr(native, "diversity_counts", lambda *_: ([], 0, 0, 0))
    assert DiversityGate(rust_preview=True).check(text) == DiversityGate().check(text)


def test_long_diversity_auto_selection_and_rollback(monkeypatch):
    from agh_cgk.skills import DiversityGate

    native = pytest.importorskip("cgk_metrics")
    measure = Mock(wraps=native.diversity_counts)
    monkeypatch.setattr(native, "diversity_counts", measure)
    text = "why and 也 but " * 2500
    monkeypatch.setenv("CGK_DISABLE_NATIVE", "1")
    expected = DiversityGate().check(text)
    monkeypatch.delenv("CGK_DISABLE_NATIVE")
    assert DiversityGate(rust_preview=False).check(text) == expected
    DiversityGate().check("why and 也 but")
    assert not measure.called
    assert DiversityGate().check(text) == expected
    measure.assert_called_once()
    measure.side_effect = RuntimeError("invalid extension")
    assert DiversityGate().check(text) == expected
