"""Pollution stress test: rejection rate, counter-evidence, verifier failures."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.retrieval.real_sources import make_polluted_corpus


def test_pollution_dataset_has_labelled_items():
    items = make_polluted_corpus()
    labels = [label for _, label in items]
    assert labels.count("clean") == 4
    assert labels.count("unlicensed") == 1
    assert labels.count("duplicate") == 5


def test_polluted_sources_are_rejected_at_high_rate_and_clean_admitted():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    items = make_polluted_corpus()
    for result, _label in items:
        loop.retriever.add(result)
    qid = loop.create_question(
        trigger="coverage_gap",
        question="Why is the sky blue?",
        expected_info_gain=0.8,
        exploration_budget=__import__("agh.contracts", fromlist=["BudgetVector"]).BudgetVector(
            compute_units=200, wall_ms=10000, usd=0.2
        ),
    )
    res = loop.search_and_ingest(question_id=qid, query="sky blue", max_tokens=50, max_usd=0.05)
    assert res["ok"]
    bad = sum(1 for _, label in items if label != "clean")
    assert res["rejected"] >= bad  # all polluted/unlicensed rejected
    rejection_rate = res["rejected"] / bad
    assert rejection_rate >= 0.9
    # clean evidence admitted, including counter-evidence
    clean_ids = set(res["evidence"])
    assert len(clean_ids) >= 4
    counter = [e for e in ctx.evidence.all() if e.counter_evidence]
    assert counter, "counter-evidence must be admitted and queryable"


def test_poisoned_verifier_failure_rejects_evidence():
    from agh.contracts import TrustLevel
    from agh.crypto import KeyRing

    from agh_cgk.retrieval import EvidenceLedger, EvidenceRejected, EvidenceSigner

    signer = EvidenceSigner(KeyRing.with_secret("retrieval", b"retrieval-secret"), "retrieval")
    ledger = EvidenceLedger(signer)
    # sign with one key ring, then verify with another -> signature must fail
    ledger.admit(
        evidence_id="e-1", question_id="q", source_uri="mock://1", source_type="mock-web", content="c", claim="x"
    )
    bad_signer = EvidenceSigner(KeyRing.with_secret("other", b"different-secret"), "retrieval")
    bad_ledger = EvidenceLedger(bad_signer)
    bad_ledger._items["e-1"] = ledger.get("e-1")
    try:
        bad_ledger.verify_entry("e-1")
    except EvidenceRejected:
        pass
    else:
        raise AssertionError("evidence signed by another key must be rejected")
    assert TrustLevel.LOCAL > 0


def test_explicit_duplicate_evidence_id_is_rejected():
    from agh.crypto import KeyRing

    from agh_cgk.retrieval import EvidenceLedger, EvidenceRejected, EvidenceSigner

    ledger = EvidenceLedger(EvidenceSigner(KeyRing.with_secret("retrieval", b"retrieval-secret"), "retrieval"))
    ledger.admit(
        evidence_id="e-1", question_id="q", source_uri="mock://1", source_type="mock-web", content="c", claim="x"
    )
    try:
        ledger.admit(
            evidence_id="e-1", question_id="q", source_uri="mock://1", source_type="mock-web", content="c", claim="x"
        )
    except EvidenceRejected:
        pass
    else:
        raise AssertionError("duplicate evidence id must be rejected")
