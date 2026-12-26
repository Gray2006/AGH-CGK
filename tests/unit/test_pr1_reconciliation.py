"""Reconcile the superseded reliability PR with the current API instead of merging stale code."""

import pytest

from agh_cgk.adapters.llm import RuleLLM
from agh_cgk.adapters.retrieval import RetrievalResult
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.reasoning.program import builtin_primitives
from agh_cgk.relation import RelationLayer
from agh_cgk.skills import SkillRejected
from agh_cgk.user_relation.adaptation import Preferences, mode_for
from agh_cgk.user_relation.curiosity import GapDetector, may_explore
from agh_cgk.user_relation.emotion import infer_appraisal
from agh_cgk.user_relation.expression import expression_scene

CLAIM = "A queue removes elements in first-in first-out order"


def test_reasoner_exact_claim_and_no_substring_false_support():
    check = builtin_primitives()["check_claim"].handler
    assert check({"claim": CLAIM, "evidence_claims": [CLAIM]})["supported"]
    assert not check({"claim": CLAIM, "evidence_claims": ["not true that " + CLAIM]})["supported"]


def test_registered_graph_checker_cannot_be_bypassed_or_reverify_history():
    ctx = CGKContext()
    loop = LearningLoop(ctx)
    ctx.skills.replay_checker = lambda c: False
    ctx.skills.candidate(skill_id="s", version="v1", scope="skill", artifact="A useful method.", source_question_id="q")
    assert not ctx.skills.verify("s", "v1", replay_ok=True, contract_ok=True)["passed"]
    ctx.skills.replay_checker = lambda c: True
    out = loop.learn_skill(question_id="q", skill_id="s2", version="v1", artifact="Explain queues with clear examples.")
    assert out["promoted"]
    with pytest.raises(SkillRejected):
        ctx.skills.verify("s2", "v1", replay_ok=False)
    assert ctx.skills.active("s2").status == "promoted"


def test_multi_source_learning_and_model_veto():
    ctx = CGKContext(llm=RuleLLM({"Question:": "REFUTED: not enough evidence"}))
    loop = LearningLoop(ctx)
    loop.retriever.add(RetrievalResult("mock://a", "mock-web", CLAIM + ". Source A explains the queue.", CLAIM))
    loop.retriever.add(RetrievalResult("mock://b", "mock-web", CLAIM + ". Source B tests queue behavior.", CLAIM))
    result = loop.run_learning_cycle(question="How does a queue work?", query="queue", use_llm=True)
    assert not result["ok"] and not ctx.memory._entries


def test_preferences_current_intent_mixed_emotion_and_multiterm():
    prefs = Preferences()
    prefs.observe("以后不要太简短，详细解释一下")
    prefs.observe("以后别太直接，温柔一点")
    assert prefs.length == "full" and not prefs.direct
    text = "刚才不想要建议，只想吐槽，现在帮我想办法"
    assert mode_for(text, infer_appraisal(text)) == "help"
    assert expression_scene("既开心又紧张") == "mixed"
    assert expression_scene("我没有生气") == "neutral"
    assert GapDetector().detect("What is cognitive dissonance?")[0].term == "cognitive dissonance"
    for message in ("我不希望你自动联网查阅情绪颗粒度", "offline only: what is cognitive dissonance?"):
        assert not may_explore(message)
        assert RelationLayer(CGKContext()).curious_lookup(query=message)["skipped"]


def test_failing_provider_is_not_retried_and_budget_released():
    class BrokenModel:
        calls = 0

        def complete(self, prompt, *, max_tokens, system=None):
            self.calls += 1
            raise TypeError("provider internal error")

    model = BrokenModel()
    ctx = CGKContext(llm=model)
    with pytest.raises(TypeError):
        ctx.call_llm("test", idempotency_key="one")
    assert model.calls == 1
    assert ctx.adapter.diagnostics()["reserved"]["execution"]["compute_units"] == 0


def test_failed_search_releases_budget():
    class BrokenRetriever:
        def search(self, *args, **kwargs):
            raise OSError("provider unavailable")

    ctx = CGKContext()
    result = LearningLoop(ctx, retriever=BrokenRetriever()).run_learning_cycle(question="Queue?", query="queue")
    assert not result["ok"] and result["stage"] == "retrieval_failed"
    assert ctx.adapter.diagnostics()["reserved"]["exploration"]["compute_units"] == 0


@pytest.mark.parametrize(
    "draft,candidate",
    [
        ("周一上午在上海开会。", "周五下午在北京开会。"),
        ("运费20元。", "运费20美元。"),
        ("今天照常营业。", "今天暂停营业。"),
    ],
)
def test_fact_sensitive_variation_cannot_change_anchors(draft, candidate):
    assert not RelationLayer(CGKContext())._better_revision("具体安排是什么？", draft, candidate)


def test_registered_checkers_run_once_per_candidate():
    ctx = CGKContext()
    calls = []

    def replay(candidate):
        calls.append("replay")
        return True

    def contract(candidate):
        calls.append("contract")
        return True

    ctx.skills.replay_checker = replay
    ctx.skills.contract_checker = contract
    out = LearningLoop(ctx).learn_skill(
        question_id="q", skill_id="s", version="v", artifact="Explain queues with clear examples."
    )
    assert out["promoted"] and calls == ["replay", "contract"]
