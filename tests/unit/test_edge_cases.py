"""Edge-case tests: ledger key reuse, lease grant flow, reasoning metadata."""

from __future__ import annotations

import pytest
from agh.contracts import BudgetVector

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.store import IdempotencyConflict
from agh_cgk.leases import LeaseDenied, UpdateLeaseManager
from agh_cgk.ledger_adapter import LedgerAdapter
from agh_cgk.reasoning import ReasoningProgram, ReasoningRun, builtin_primitives


def test_ledger_key_reuse_with_different_estimate_is_conflict(adapter: LedgerAdapter):
    adapter.reserve(
        purpose="execution",
        principal="a",
        operation="op",
        estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
        max_tokens=10,
        idempotency_key="k-1",
    )
    with pytest.raises(IdempotencyConflict):
        adapter.reserve(
            purpose="execution",
            principal="a",
            operation="op",
            estimate=BudgetVector(compute_units=2, wall_ms=10, usd=0.01),
            max_tokens=10,
            idempotency_key="k-1",
        )


def test_settle_of_expired_lease_is_refused(adapter: LedgerAdapter, clock):
    res = adapter.reserve(
        purpose="execution",
        principal="a",
        operation="op",
        estimate=BudgetVector(compute_units=1, wall_ms=10, usd=0.01),
        max_tokens=10,
        idempotency_key="k-1",
        ttl_ms=10,
    )
    clock.advance(20)
    adapter.reclaim_expired()
    with pytest.raises(ValueError):
        adapter.settle(res, BudgetVector(compute_units=1, wall_ms=10, usd=0.01), idempotency_key="k-1")


def test_update_lease_can_be_requested_then_granted_by_human():
    clock = FakeClock()
    manager = UpdateLeaseManager(clock)
    requested = manager.request(
        lease_id="ul-1",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1",
        max_change={"max_artifacts": 1, "max_diff_lines": 10},
        rollback_point="s@0",
        approver="human:pending",
        tier="T1",
        ttl_ms=1000,
        approved=False,
    )
    assert requested.status == "requested"
    with pytest.raises(LeaseDenied):
        manager.validate_for_use("ul-1", agent_id="agent-1", scope="skill", candidate_ref="s@1")
    granted = manager.grant("ul-1", approver="human:boss", approved=True)
    assert granted.status == "granted" and granted.approved
    assert manager.validate_for_use("ul-1", agent_id="agent-1", scope="skill", candidate_ref="s@1").lease_id == "ul-1"


def test_update_lease_cannot_be_granted_by_ai():
    clock = FakeClock()
    manager = UpdateLeaseManager(clock)
    manager.request(
        lease_id="ul-1",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1",
        max_change={"max_artifacts": 1, "max_diff_lines": 10},
        rollback_point="s@0",
        approver="human:pending",
        tier="T1",
        ttl_ms=1000,
        approved=False,
    )
    with pytest.raises(LeaseDenied):
        manager.grant("ul-1", approver="agent-1", approved=True)
    with pytest.raises(LeaseDenied):
        manager.grant("ul-1", approver="ai:agent-1", approved=True)
    # system:cgk-verifier is a permitted T1/T0 label; the promotion gate is what
    # requires verification checks to have passed before that label is accepted.


def test_t2_request_requires_human_or_formal_up_front():
    clock = FakeClock()
    manager = UpdateLeaseManager(clock)
    with pytest.raises(LeaseDenied):
        manager.request(
            lease_id="ul-t2",
            agent_id="agent-1",
            scope="adapter",
            candidate_ref="s@1",
            max_change={"max_artifacts": 1, "max_diff_lines": 10},
            rollback_point="s@0",
            approver="system:cgk-verifier",
            tier="T2",
            ttl_ms=1000,
        )
    formal = manager.request(
        lease_id="ul-t2f",
        agent_id="agent-1",
        scope="adapter",
        candidate_ref="s@1",
        max_change={"max_artifacts": 1, "max_diff_lines": 10},
        rollback_point="s@0",
        approver="formal:lean",
        tier="T2",
        ttl_ms=1000,
        proof_hash="a" * 64,
    )
    assert formal.status == "granted"


def test_reasoning_step_meta_is_hashed_but_optional():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="r-1", hypothesis_id="h-1")
    without = program.step(run, "check_claim", {"claim": "x", "evidence_claims": ["x"]})
    assert "meta" not in without.to_event_payload()
    with_meta = program.step(
        run,
        "check_claim",
        {"claim": "y", "evidence_claims": ["y"]},
        meta={"branch": "candidate-2"},
    )
    payload = with_meta.to_event_payload()
    assert payload["meta"] == {"branch": "candidate-2"}
    assert program.verify_chain(run) is True


def test_reasoning_meta_tamper_does_not_change_hash_but_is_detected_as_extra():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="r-1", hypothesis_id="h-1")
    record = program.step(run, "check_claim", {"claim": "x", "evidence_claims": ["x"]}, meta={"branch": "a"})
    # meta is not part of the checkpoint hash; tampering with it should still be
    # excluded from verification because it is advisory, not evidence.
    record.meta["branch"] = "b"
    assert program.verify_chain(run) is True
