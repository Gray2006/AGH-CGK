"""Integration tests for the ordinary learning path with deterministic sources."""

import pytest

from agh_cgk.adapters.llm import RuleLLM
from agh_cgk.adapters.retrieval import RetrievalResult
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.relation import RelationLayer

CLAIM = "A FIFO queue serves the first arrival before later entries."
TASK = {"question": "How does a queue work?", "query": "FIFO", "skill_id": "skill:queue"}


def learn():
    ctx = CGKContext(llm=RuleLLM({"How": "First in, first out."}))
    loop = LearningLoop(ctx)
    for i in [1, 2]:
        loop.retriever.add(RetrievalResult(f"mock://source{i}/doc", "mock-local", f"{i} {CLAIM}", CLAIM))
    result = loop.run_learning_cycle(**TASK)
    assert ctx.memory.retrieve_verified(result["memory_id"]).content == CLAIM
    assert result["skill_v1"]["promoted"]
    return loop, result


def test_no_task_does_not_invent_questions():
    loop = LearningLoop(CGKContext())
    assert loop.run_learning_cycle()["stage"] == "idle"
    assert not loop.ctx.store.events


def test_repeat_and_application():
    loop, _ = learn()
    assert loop.run_learning_cycle(**TASK)["stage"] == "unchanged"
    chat = RelationLayer(loop.ctx)
    answer = chat.converse(user_message=TASK["question"])
    assert answer["applied_skills"] and CLAIM in loop.ctx.llm.calls[-1]["prompt"]
    assert not loop.ctx.skills.relevant("unrelated")


def test_automatic_rollback():
    loop, result = learn()
    ctx = loop.ctx
    old = ctx.skills.active("skill:queue")
    assert loop.learn_skill(
        question_id=result["question_id"],
        skill_id="skill:queue",
        version="new",
        artifact="Explain queue ordering with the example of shoppers in a line.",
    )["promoted"]

    def score(i):
        return loop.record_outcome("skill:queue", "new", sample_id=str(i), passed=False)

    assert not score(1)["rolled_back"]
    assert score(1)["duplicate"]
    assert not score(2)["rolled_back"]
    assert score(3)["rolled_back"]
    assert ctx.skills.relevant("queue") == [old]
    with pytest.raises(ValueError):
        score(4)
    assert ctx.store.check_recorded_digests() == []


def test_first_version_suspension():
    loop, _ = learn()
    s = loop.ctx.skills.active("skill:queue")
    for i in range(3):
        result = loop.record_outcome(s.skill_id, s.version, sample_id=str(i), passed=False)
    assert result["suspended"] and not loop.ctx.skills.relevant("queue")


def test_different_emotional_guidance():
    messages = ["我很生气", "我很难过", "我很焦虑", "我又开心又紧张"]
    prompts = [
        RelationLayer(CGKContext(llm=RuleLLM({"我": "我听着。"}))).converse(user_message=m)["system_prompt_hash"]
        for m in messages
    ]
    assert len(set(prompts)) == 4


def test_new_loop_in_same_context_and_missing_checker():
    first, _ = learn()
    second = LearningLoop(first.ctx)
    for n in [1, 2]:
        second.retriever.add(
            RetrievalResult(
                f"mock://{n}", "mock-web", f"FIFO example {n}", "FIFO queue: the earliest item leaves first."
            )
        )
    out = second.run_learning_cycle(**TASK)
    assert out["stage"] == "pending_evaluation"
    assert first.ctx.skills.active("skill:queue").artifact == CLAIM


def test_no_evidence_no_memory():
    result = LearningLoop(CGKContext()).run_learning_cycle(**TASK)
    assert not result["ok"] and "memory_id" not in result


def test_negative_verdict_never_promotes():
    ctx = CGKContext(llm=RuleLLM({"": "REFUTED"}))
    loop = LearningLoop(ctx)
    loop.retriever.add(RetrievalResult("mock://first", "mock-local", CLAIM, CLAIM))
    result = loop.run_learning_cycle(**TASK, use_llm=True)
    assert not result["ok"] and not ctx.skills.active("skill:queue")
    assert "memory_id" not in result
