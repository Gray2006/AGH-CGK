"""v0.4.0 reasoning chain, appraisal emotion, empathy planning, human-likeness tests."""

from __future__ import annotations

from agh_cgk.reasoning import (
    LeastToMost,
    StepVerifier,
    SymbolicRule,
    ThoughtTree,
    apply_rules,
    react_trace,
    self_consistency,
)
from agh_cgk.user_relation import (
    Appraisal,
    DialoguePlanner,
    EmpathyPlanner,
    HumanLikenessScorer,
    StyleAuditor,
    emotion_from_appraisal,
)
from agh_cgk.user_relation.emotion import EMPATHY_STRATEGIES


def test_thought_tree_branches_checkpoints_and_prunes():
    tree = ThoughtTree(tree_id="t1")
    root = tree.add_node(node_id="n0", primitive="start", payload={"q": "x"}, output={"v": 0}, score=0.1)
    tree.add_node(node_id="n1", primitive="branch", payload={"q": "x"}, output={"v": 1}, score=0.9, parent_id="n0")
    tree.add_node(node_id="n2", primitive="branch", payload={"q": "x"}, output={"v": 2}, score=0.2, parent_id="n0")
    tree.add_node(node_id="n3", primitive="branch", payload={"q": "x"}, output={"v": 3}, score=0.5, parent_id="n0")
    assert root.children == ["n1", "n2", "n3"]
    assert tree.best_path_to("n2") == ["n0", "n2"]
    removed = tree.prune(keep=2)
    assert removed == ["n2"]
    assert "n2" not in tree.nodes
    assert tree.nodes["n0"].children == ["n1", "n3"]
    # checkpoint depends on parent and payload
    assert tree.nodes["n1"].checkpoint_hash != tree.nodes["n3"].checkpoint_hash


def test_step_verifier_marks_nodes_and_leaf_filter():
    tree = ThoughtTree(tree_id="t2")
    tree.add_node(node_id="a", primitive="p", payload={}, output={"ok": True}, score=0.9, verified=None)
    tree.add_node(node_id="b", primitive="p", payload={}, output={"ok": False}, score=0.8)
    verifier = StepVerifier(verifier=lambda node: bool(node.output.get("ok")))
    results = verifier.verify_all(tree)
    assert results == {"a": True, "b": False}
    assert [n.node_id for n in tree.leaves(verified_only=True)] == ["a"]


def test_self_consistency_majority_and_tie_break():
    vote = self_consistency(["A", "B", "A", "B", "A"])
    assert vote.answer == "A" and vote.votes == 3 and vote.confidence == 0.6
    tie = self_consistency(["A", "B"])
    assert tie.answer == "A"


def test_symbolic_rule_forward_chaining_trace():
    rules = [
        SymbolicRule("r1", ("a",), "b"),
        SymbolicRule("r2", ("b",), "c"),
        SymbolicRule("r3", ("x",), "y"),
    ]
    trace = apply_rules({"a"}, rules)
    assert [step["conclusion"] for step in trace] == ["b", "c"]
    assert trace[0]["round"] == 0 and trace[1]["round"] == 1


def test_least_to_most_orders_subanswers():
    def solver(problem: str, prior: list[str]) -> str:
        return f"{problem}:{len(prior)}"

    result = LeastToMost().run(problem="final", subproblems=["s1", "s2"], solver=solver)
    assert result["subanswers"] == ["s1:0", "s2:1"]
    assert result["answer"] == "final:2"


def test_react_trace_is_bounded_and_structured():
    trace = react_trace(
        observations=[{"thought": "look up", "action": {"tool": "search"}}, {"thought": "summarize", "action": None}],
        action=lambda payload: {"found": payload["tool"] == "search"},
        max_steps=4,
    )
    assert [s["step"] for s in trace] == [0, 1]
    assert trace[0]["observation"] == {"found": True}
    assert trace[1]["action"] is None


def test_appraisal_maps_to_occ_labels_and_policy():
    joy = emotion_from_appraisal(Appraisal(goal_congruence=0.9, agency="other", certainty=0.8))
    assert joy.label == "joy"
    concern = emotion_from_appraisal(Appraisal(goal_congruence=0.2, agency="other", certainty=0.4, controllability=0.5))
    assert concern.label == "concern"
    assert concern.policy.acknowledgement is True
    sadness = emotion_from_appraisal(
        Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.1, certainty=0.8)
    )
    assert sadness.label == "sadness"
    assert "toxic_positivity" in sadness.policy.avoid
    calm = emotion_from_appraisal(Appraisal(goal_congruence=0.5, certainty=0.8))
    assert calm.label == "calm"


def test_empathy_planner_selects_strategy_and_high_intensity_note():
    plan = EmpathyPlanner().plan(
        Appraisal(goal_congruence=0.05, agency="circumstance", controllability=0.1, certainty=0.9)
    )
    assert plan["strategy"] in {s[0] for s in EMPATHY_STRATEGIES}
    assert plan["emotion"]["label"] == "sadness"
    assert plan["emotion"]["policy"]["acknowledgement"] is True


def test_dialogue_planner_orders_moves_with_clarify_when_uncertain():
    appraisal = Appraisal(goal_congruence=0.5, certainty=0.1)
    plan = DialoguePlanner().plan(
        intent="answer why sky is blue",
        appraisal=appraisal,
        persona_signals=[{"attribute": "prefers_direct"}],
        max_sentences=3,
    )
    moves = [m["move"] for m in plan["moves"]]
    assert moves[0] == "acknowledge" and "answer" in moves
    assert "clarify" in moves
    assert plan["max_sentences"] == 3
    assert plan["persona_hints"] == ["prefers_direct"]


def test_human_likeness_penalizes_sycophancy_and_empty():
    scorer = HumanLikenessScorer()
    empty = scorer.score("")
    assert empty.total == 0.0 and empty.penalty == 1.0
    syco = scorer.score("You're absolutely right! What a great idea! I completely agree with everything.")
    assert syco.penalty >= 0.5
    natural = scorer.score(
        "Rayleigh scattering explains why the sky looks blue; shorter wavelengths scatter more. Does that help?",
        persona_signals=[{"attribute": "prefers_direct"}],
    )
    assert natural.total > syco.total
    assert natural.notes == () or "too_short" not in natural.notes


def test_human_likeness_length_bell_and_personalization():
    scorer = HumanLikenessScorer(ideal_min_words=5, ideal_max_words=20)
    short = scorer.score("too short")
    assert short.length_score < 1.0 and "too_short" in short.notes
    long = scorer.score("word " * 60)
    assert long.length_score < 1.0 and "too_long" in long.notes
    text = "I know prefers direct matters here and here is a clear answer with enough words to fit."
    with_persona = scorer.score(text, persona_signals=[{"attribute": "prefers_direct"}])
    without = scorer.score(text)
    assert with_persona.personalization >= without.personalization


def test_style_auditor_sampling_does_not_break_human_likeness():
    auditor = StyleAuditor(sample_rate=0.0)
    assert auditor.audit("r1", "You're absolutely right! What a great idea!") == []
