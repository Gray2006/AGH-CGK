"""Run the ordinary learning path offline with two synthetic documents."""

from agh_cgk.adapters.llm import RuleLLM
from agh_cgk.adapters.retrieval import RetrievalResult
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.relation import RelationLayer


def main():
    question = "How does a queue work?"
    ctx = CGKContext(llm=RuleLLM({question: "First in, first out."}))
    loop = LearningLoop(ctx)
    claim = "A FIFO queue serves the first arrival before later entries."
    for source, example in [("books", "a bookstore checkout"), ("bus", "a bus stop")]:
        loop.retriever.add(RetrievalResult(f"mock://{source}", "mock-local", f"{claim} Think of {example}.", claim))
    result = loop.run_learning_cycle(question=question, query="FIFO", skill_id="skill:queue")
    assert result["skill_v1"]["promoted"]
    reply = RelationLayer(ctx).converse(user_message=question)
    assert claim in ctx.llm.calls[-1]["prompt"]
    print("Evidence:", result["search"]["evidence"])
    print("Active reference:", reply["applied_skills"])
    print("Scripted response:", reply["text"])


if __name__ == "__main__":
    main()
