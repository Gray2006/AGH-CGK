"""P4 prototypes: formal gateway, Merkle federation, QQ bridge."""

from __future__ import annotations

from agh_cgk.adapters.qq import MockQQ, QQMessage
from agh_cgk.adapters.qq_bridge import QQBridge
from agh_cgk.events.clock import FakeClock
from agh_cgk.federation import federate_bundles, inclusion_proof, merkle_root, verify_federation, verify_inclusion
from agh_cgk.formal import FormalVerifier, SafetyObligation
from agh_cgk.governance.gate import GovernanceGate
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.relation import RelationLayer


def test_formal_gateway_produces_t2_proof_and_gate_accepts_it():
    verifier = FormalVerifier()
    obligation = SafetyObligation(
        name="safety-1", property="budget_cap_unchanged", context={"cap_before": 0.15, "cap_after": 0.15}
    )
    formal = verifier.gate_payload(obligation)
    assert formal["passed"] is True and len(formal["formal_proof_hash"]) == 64
    assert verifier.verify_proof(obligation, formal["formal_proof_hash"]) is True
    gate = GovernanceGate()
    decision = gate.decide(
        scope="adapter",
        applicant="agent-1",
        approver=formal["approver"],
        formal_proof_hash=formal["formal_proof_hash"],
        checks_passed=True,
        formal_required=True,
    )
    assert decision["allowed"] is True and decision["tier"] == "T2"


def test_formal_gateway_fails_closed_on_unknown_and_violated_obligations():
    verifier = FormalVerifier()
    unknown = SafetyObligation(name="u", property="something_else", context={})
    assert verifier.prove(unknown).passed is False
    raised = SafetyObligation(name="r", property="budget_cap_unchanged", context={"cap_before": 0.15, "cap_after": 0.5})
    assert verifier.prove(raised).passed is False
    assert verifier.prove(raised).proof_hash == ""
    scope = SafetyObligation(name="s", property="scope_subset", context={"requested_scope": ["prompt", "weights"]})
    assert verifier.prove(scope).passed is False


def test_merkle_inclusion_proofs_verify():
    leaves = ["a", "b", "c", "d", "e"]
    root = merkle_root(leaves)
    for index, leaf in enumerate(leaves):
        proof = inclusion_proof(leaves, index)
        assert verify_inclusion(leaf, proof, root), index
        assert not verify_inclusion(leaf + "-tampered", proof, root)


def test_federated_bundle_roots_verify_across_instances():
    bundles = [
        {"bundle_schema": "agh-cgk-audit-bundle/2.0", "head": "a" * 64, "event_count": 12},
        {"bundle_schema": "agh-cgk-audit-bundle/2.0", "head": "b" * 64, "event_count": 34},
    ]
    federated = federate_bundles(bundles)
    assert federated["instances"] == 2
    assert verify_federation(bundles, federated["root"]) is True
    tampered = [bundles[0], {**bundles[1], "event_count": 35}]
    assert verify_federation(tampered, federated["root"]) is False


def test_qq_bridge_only_handles_private_text_and_never_self_triggers():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    qid = loop.create_question(
        trigger="curiosity",
        question="q",
        expected_info_gain=0.5,
        exploration_budget=__import__("agh.contracts", fromlist=["BudgetVector"]).BudgetVector(
            compute_units=100, wall_ms=1000, usd=0.1
        ),
    )
    relation = RelationLayer(ctx)
    bridge = QQBridge(ctx=ctx, relation=relation, transport=MockQQ())
    group = QQMessage(message_id="m-1", chat_type="group", sender_id="u", text="hi")
    assert bridge.receive(group)["handled"] is False
    private = QQMessage(message_id="m-2", chat_type="private", sender_id="u", text="hello")
    assert bridge.receive(private)["handled"] is True
    assert bridge.receive(private)["reason"] == "duplicate"
    assert (
        bridge.proactive_from_decision({"decision": "suppressed", "trigger_id": "t"}, sender_id="u", text="x") is None
    )
    sent = bridge.proactive_from_decision({"decision": "sent", "trigger_id": "t"}, sender_id="u", text="follow up")
    assert sent is not None and sent.reply_to == "cgk-proactive"
    assert qid
