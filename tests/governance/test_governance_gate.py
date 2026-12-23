"""Governance tests: T0/T1/T2 routing, AI self-approval rejected, T2 needs human/formal."""

from __future__ import annotations

from agh_cgk.governance.gate import GovernanceGate, RiskRouter


def test_router_tiers():
    router = RiskRouter()
    assert router.assess(scope="prompt").tier == "T0"
    assert router.assess(scope="skill").tier == "T1"
    assert router.assess(scope="adapter", formal_required=True).tier == "T2"
    assert router.assess(scope="prompt", affects_safety_boundary=True).tier == "T2"
    assert router.assess(scope="prompt", affects_frozen_layer=True).tier == "T2"
    assert router.assess(scope="weights").tier == "T2"
    assert router.assess(scope="prompt", user_facing=True).tier == "T1"


def test_t0_auto_release():
    gate = GovernanceGate()
    decision = gate.decide(scope="prompt", applicant="agent-1", approver="system:cgk-verifier", checks_passed=True)
    assert decision["allowed"] is True
    assert decision["tier"] == "T0"


def test_t1_requires_checks_or_human():
    gate = GovernanceGate()
    denied = gate.decide(scope="skill", applicant="agent-1", approver="system:cgk-verifier", checks_passed=False)
    assert denied["allowed"] is False
    assert denied["reason"] == "t1_requires_verification_or_human"
    allowed = gate.decide(scope="skill", applicant="agent-1", approver="system:cgk-verifier", checks_passed=True)
    assert allowed["allowed"] is True


def test_agent_cannot_self_approve():
    gate = GovernanceGate()
    for approver in ("agent-1", "agent:agent-1", "ai:agent-1"):
        decision = gate.decide(scope="skill", applicant="agent-1", approver=approver, checks_passed=True)
        assert decision["allowed"] is False
        assert decision["reason"] == "agent_cannot_self_approve"


def test_t2_requires_human_or_formal():
    gate = GovernanceGate()
    denied = gate.decide(
        scope="adapter", applicant="agent-1", approver="system:cgk-verifier", checks_passed=True, formal_required=True
    )
    assert denied["allowed"] is False
    assert denied["reason"] == "t2_requires_human_or_formal"
    human = gate.decide(
        scope="adapter",
        applicant="agent-1",
        approver="human:operator",
        human_approved=True,
        checks_passed=True,
        formal_required=True,
    )
    assert human["allowed"] is True and human["tier"] == "T2"
    gate2 = GovernanceGate()
    formal = gate2.decide(
        scope="adapter",
        applicant="agent-1",
        approver="formal:lean",
        formal_proof_hash="a" * 64,
        checks_passed=True,
        formal_required=True,
    )
    assert formal["allowed"] is True
    gate3 = GovernanceGate()
    formal_missing = gate3.decide(
        scope="adapter",
        applicant="agent-1",
        approver="formal:lean",
        formal_proof_hash=None,
        checks_passed=True,
        formal_required=True,
    )
    assert formal_missing["allowed"] is False


def test_frozen_layer_write_is_denied():
    import tempfile
    from pathlib import Path

    from agh.frozen import FrozenLayer

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "thresholds.json").write_text("{}", encoding="utf-8")
        frozen = FrozenLayer(root)
        gate = GovernanceGate()
        from agh.governance import GovernanceMachine

        gate.machine = GovernanceMachine(frozen=frozen)
        decision = gate.decide(
            scope="threshold",
            applicant="agent-1",
            approver="system:cgk-verifier",
            checks_passed=True,
            change_paths=[str(root / "thresholds.json")],
        )
        assert decision["allowed"] is False


def test_history_is_recorded():
    gate = GovernanceGate()
    gate.decide(scope="prompt", applicant="agent-1", approver="system:cgk-verifier", checks_passed=True)
    assert len(gate.history()) == 1


def test_arena_arbitration_is_deterministic():
    from agh_cgk.governance.arena_adapter import ArenaArbiter

    hyps = [
        {"hypothesis_id": "h-1", "statement": "a", "features": ["a", "b"], "score": 0.8},
        {"hypothesis_id": "h-2", "statement": "b", "features": ["c", "d"], "score": 0.3},
    ]
    first = ArenaArbiter(seed=7).arbitrate_scored(hyps)
    second = ArenaArbiter(seed=7).arbitrate_scored(hyps)
    assert first == second
    assert first["winner"] == "h-1"
