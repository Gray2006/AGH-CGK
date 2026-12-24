"""Style auditor sampling: default 1.0 audits everything; sampling is deterministic."""

from __future__ import annotations

from agh_cgk.user_relation import StyleAuditor

SYCOPHANTIC = "You're absolutely right! What a great idea!"


def test_default_sample_rate_audits_everything():
    auditor = StyleAuditor()
    flags = auditor.audit("r-1", SYCOPHANTIC)
    assert any(f.flag_type == "sycophancy" for f in flags)
    stats = auditor.stats()
    assert stats["audits"] == 1.0 and stats["sampled"] == 1.0
    assert stats["effective_sample_rate"] == 1.0


def test_sample_rate_zero_disables_audits():
    auditor = StyleAuditor(sample_rate=0.0)
    assert auditor.audit("r-1", SYCOPHANTIC) == []
    stats = auditor.stats()
    assert stats["sampled"] == 0.0


def test_sampling_is_deterministic_for_same_text():
    a = StyleAuditor(sample_rate=0.5)
    b = StyleAuditor(sample_rate=0.5)
    text = "a normal response without any flags at all."
    for _ in range(5):
        assert a.audit("r", text) == b.audit("r", text)


def test_sampling_rate_is_approximately_honoured_over_many_inputs():
    auditor = StyleAuditor(sample_rate=0.3)
    for i in range(200):
        auditor.audit(f"r-{i}", f"ordinary response number {i} with several words.")
    effective = auditor.stats()["effective_sample_rate"]
    assert 0.15 <= effective <= 0.45
