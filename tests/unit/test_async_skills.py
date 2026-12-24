"""P1 async diversity recheck: conditional promotion then rollback on failure."""

from __future__ import annotations

from agh_cgk.events.clock import FakeClock
from agh_cgk.governance.gate import GovernanceGate
from agh_cgk.leases import UpdateLeaseManager
from agh_cgk.skills import DiversityGate, SkillGraph

DIVERSE = (
    "Rayleigh scattering happens when sunlight meets air molecules; does that explain the blue sky? "
    "Shorter wavelengths scatter far more, but violet is absorbed less than blue is. "
    "However, human eyes are more sensitive to blue, so the sky reads blue although violet scatters too."
)


def _graph():
    clock = FakeClock()
    gate = GovernanceGate()
    leases = UpdateLeaseManager(clock)
    return SkillGraph(gate, leases), leases, clock


def test_diversity_cache_hits_on_repeat_and_does_not_duplicate_work():
    gate = DiversityGate()
    first = gate.check(DIVERSE)
    second = gate.check(DIVERSE)
    assert first == second
    stats = gate.cache_stats()
    assert stats == {"hits": 1, "misses": 1, "entries": 1}
    gate.check("a completely different sentence with enough words and structure.")
    assert gate.cache_stats()["misses"] == 2


def test_conditional_promotion_goes_live_then_failing_recheck_rolls_back():
    graph, leases, _clock = _graph()
    graph.candidate(skill_id="s", version="1.0.0", scope="skill", artifact=DIVERSE, source_question_id="q")
    v1 = graph.verify("s", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE)
    lease1 = leases.request(
        lease_id="ul-1",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1.0.0",
        max_change={"max_artifacts": 1, "max_diff_lines": 100},
        rollback_point="none",
        approver="human:boss",
        tier="T1",
        ttl_ms=60_000,
    )
    graph.promote(
        "s", "1.0.0", applicant="agent-1", lease_id=lease1.lease_id, tier="T1", checks=v1["checks"], human_approved=True
    )
    bad = "word " * 60
    graph.candidate(skill_id="s", version="1.1.0", scope="skill", artifact=bad, source_question_id="q")
    v2 = graph.verify("s", "1.1.0", replay_ok=True, contract_ok=True, diversity_required=False, candidate_text=bad)
    lease2 = leases.request(
        lease_id="ul-2",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1.1.0",
        max_change={"max_artifacts": 1, "max_diff_lines": 100},
        rollback_point="1.0.0",
        approver="human:boss",
        tier="T1",
        ttl_ms=60_000,
    )
    promoted = graph.promote_conditional(
        "s",
        "1.1.0",
        applicant="agent-1",
        lease_id=lease2.lease_id,
        tier="T1",
        checks={"replay": True, "contract": True, "diversity": False},
        human_approved=True,
    )
    assert promoted["pending_recheck"] is True
    assert graph.active("s").version == "1.1.0"
    recheck = graph.recheck("s")
    assert recheck["recheck_passed"] is False
    assert graph.active("s").version == "1.0.0"
    assert graph.get("s").pending_recheck is False

    class _v1_check:
        pass

    assert v2["checks"]["replay"] is True

    class _c:
        pass

    check = graph.diversity.cache_stats()
    assert check["entries"] >= 2


def test_conditional_promotion_passing_recheck_clears_pending():
    graph, leases, _clock = _graph()
    graph.candidate(skill_id="s", version="1.0.0", scope="skill", artifact=DIVERSE, source_question_id="q")
    v1 = graph.verify("s", "1.0.0", replay_ok=True, contract_ok=True, diversity_required=True, candidate_text=DIVERSE)
    lease = leases.request(
        lease_id="ul-1",
        agent_id="agent-1",
        scope="skill",
        candidate_ref="s@1.0.0",
        max_change={"max_artifacts": 1, "max_diff_lines": 100},
        rollback_point="none",
        approver="human:boss",
        tier="T1",
        ttl_ms=60_000,
    )
    graph.promote_conditional(
        "s",
        "1.0.0",
        applicant="agent-1",
        lease_id=lease.lease_id,
        tier="T1",
        checks={"replay": True, "contract": True, "diversity": False},
        human_approved=True,
    )
    result = graph.recheck("s")
    assert result["recheck_passed"] is True
    assert graph.get("s").pending_recheck is False
    assert v1["checks"]["replay"] is True
