"""Skill tests: promotion requires replay/contract/diversity, scope and lease checks, rollback."""

from __future__ import annotations

import pytest

from agh_cgk.events.clock import FakeClock
from agh_cgk.governance.gate import GovernanceGate
from agh_cgk.leases import LeaseDenied, UpdateLeaseManager
from agh_cgk.skills import DiversityGate, SkillGraph, SkillRejected

DIVERSE_TEXT = (
    "Rayleigh scattering happens when sunlight meets air molecules; does that explain the blue sky? "
    "Shorter wavelengths scatter far more, but violet is absorbed less than blue is. "
    "However, human eyes are more sensitive to blue, so the sky reads blue although violet scatters too."
)


def _graph(clock: FakeClock) -> tuple[SkillGraph, GovernanceGate, UpdateLeaseManager]:
    gate = GovernanceGate()
    leases = UpdateLeaseManager(clock)
    return SkillGraph(gate, leases), gate, leases


def _candidate(graph: SkillGraph, version: str = "1.0.0") -> None:
    graph.candidate(
        skill_id="skill:1",
        version=version,
        scope="skill",
        artifact=DIVERSE_TEXT,
        source_question_id="q-1",
    )


def _grant(
    managers: UpdateLeaseManager, clock: FakeClock, candidate_ref: str, approver: str = "human:boss", **kw
) -> str:
    lease = managers.request(
        lease_id=f"ul-{candidate_ref}",
        agent_id="agent-1",
        scope="skill",
        candidate_ref=candidate_ref,
        max_change={"max_artifacts": 1, "max_diff_lines": 50},
        rollback_point="1.0.0",
        approver=approver,
        tier=kw.get("tier", "T1"),
        ttl_ms=kw.get("ttl_ms", 60_000),
    )
    return lease.lease_id


def test_diversity_gate_rejects_repetitive_text():
    gate = DiversityGate()
    bad = "the same phrase over and over and over and over again " * 10
    assert gate.check(bad).passed is False
    report = gate.check(DIVERSE_TEXT)
    assert report.entropy_rate > 0.5
    assert report.unique_trigrams > 0.5


def test_diversity_gate_rejects_too_short():
    assert DiversityGate().check("short").passed is False


def test_verify_fails_replay_and_blocks_promotion(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph)
    result = graph.verify(
        "skill:1", "1.0.0", replay_ok=False, contract_ok=True, diversity_required=True, candidate_text=DIVERSE_TEXT
    )
    assert result["passed"] is False
    lease_id = _grant(leases, clock, "skill:1@1.0.0")
    with pytest.raises(SkillRejected):
        graph.promote("skill:1", "1.0.0", applicant="agent-1", lease_id=lease_id, tier="T1", checks=result["checks"])


def test_diversity_failure_blocks_user_facing_promotion(clock: FakeClock):
    graph, _, _leases = _graph(clock)
    graph.candidate(
        skill_id="skill:1",
        version="1.0.0",
        scope="skill",
        artifact="spam spam spam spam spam spam spam spam * 10",
        source_question_id="q-1",
    )
    result = graph.verify("skill:1", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True)
    assert result["passed"] is False
    assert result["checks"]["diversity"] is False
    with pytest.raises(SkillRejected):
        graph.promote(
            "skill:1", "1.0.0", applicant="agent-1", lease_id="ul", tier="T1", checks=result["checks"], user_facing=True
        )


def test_ai_agent_cannot_self_promote(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph)
    result = graph.verify(
        "skill:1", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE_TEXT
    )
    assert result["passed"] is True
    with pytest.raises(LeaseDenied):
        leases.request(
            lease_id="ul-1",
            agent_id="agent-1",
            scope="skill",
            candidate_ref="skill:1@1.0.0",
            max_change={"max_artifacts": 1, "max_diff_lines": 10},
            rollback_point="none",
            approver="agent-1",
            tier="T1",
            ttl_ms=1000,
        )


def test_promotion_requires_verified_candidate(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph)
    lease_id = _grant(leases, clock, "skill:1@1.0.0")
    with pytest.raises(SkillRejected):
        graph.promote(
            "skill:1",
            "1.0.0",
            applicant="agent-1",
            lease_id=lease_id,
            tier="T1",
            checks={"replay": True, "contract": True, "diversity": True},
        )


def test_scope_outside_lease_is_rejected(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph)
    result = graph.verify(
        "skill:1", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE_TEXT
    )
    lease = leases.request(
        lease_id="ul-other",
        agent_id="agent-1",
        scope="adapter",
        candidate_ref="skill:1@1.0.0",
        max_change={"max_artifacts": 1, "max_diff_lines": 10},
        rollback_point="none",
        approver="human:boss",
        tier="T1",
        ttl_ms=1000,
    )
    with pytest.raises(SkillRejected):
        graph.promote(
            "skill:1", "1.0.0", applicant="agent-1", lease_id=lease.lease_id, tier="T1", checks=result["checks"]
        )


def test_expired_lease_blocks_promotion(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph)
    result = graph.verify(
        "skill:1", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE_TEXT
    )
    lease_id = _grant(leases, clock, "skill:1@1.0.0", ttl_ms=10)
    clock.advance(100)
    with pytest.raises(SkillRejected):
        graph.promote("skill:1", "1.0.0", applicant="agent-1", lease_id=lease_id, tier="T1", checks=result["checks"])


def test_max_change_is_enforced(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph)
    result = graph.verify(
        "skill:1", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE_TEXT
    )
    lease_id = _grant(leases, clock, "skill:1@1.0.0")
    with pytest.raises(SkillRejected):
        graph.promote(
            "skill:1",
            "1.0.0",
            applicant="agent-1",
            lease_id=lease_id,
            tier="T1",
            checks=result["checks"],
            change={"artifacts": 5, "diff_lines": 1},
        )


def test_promotion_and_rollback_restores_previous_version(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph, "1.0.0")
    r1 = graph.verify(
        "skill:1", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE_TEXT
    )
    lease1 = _grant(leases, clock, "skill:1@1.0.0")
    p1 = graph.promote(
        "skill:1", "1.0.0", applicant="agent-1", lease_id=lease1, tier="T1", checks=r1["checks"], human_approved=True
    )
    assert p1["version"] == "1.0.0"
    clock.advance(1000)
    graph.candidate(
        skill_id="skill:1",
        version="1.1.0",
        scope="skill",
        artifact=DIVERSE_TEXT + " Extra detail on scattering.",
        source_question_id="q-2",
    )
    r2 = graph.verify(
        "skill:1",
        "1.1.0",
        replay_ok=True,
        contract_ok=True,
        diversity_required=True,
        candidate_text=DIVERSE_TEXT + " Extra detail on scattering.",
    )
    lease2 = _grant(leases, clock, "skill:1@1.1.0")
    graph.promote(
        "skill:1", "1.1.0", applicant="agent-1", lease_id=lease2, tier="T1", checks=r2["checks"], human_approved=True
    )
    assert graph.active("skill:1").version == "1.1.0"
    rb = graph.rollback("skill:1", reason="regression")
    assert rb["to_version"] == "1.0.0"
    assert graph.active("skill:1").version == "1.0.0"


def test_rollback_without_target_is_rejected(clock: FakeClock):
    graph, _, leases = _graph(clock)
    _candidate(graph, "1.0.0")
    r1 = graph.verify(
        "skill:1", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE_TEXT
    )
    lease1 = _grant(leases, clock, "skill:1@1.0.0")
    graph.promote(
        "skill:1", "1.0.0", applicant="agent-1", lease_id=lease1, tier="T1", checks=r1["checks"], human_approved=True
    )
    with pytest.raises(SkillRejected):
        graph.rollback("skill:1", reason="no target")
