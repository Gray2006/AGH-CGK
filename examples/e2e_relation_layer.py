"""M5 demo: Persona -> proactive outreach -> emotion rendering -> diversity gate."""

from __future__ import annotations

import json

from agh.contracts import BudgetVector

from agh_cgk.adapters import RetrievalResult
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.relation import RelationLayer
from agh_cgk.skills import DiversityGate


def main() -> int:
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.retriever.add(retrieval_result())
    qid = loop.create_question(
        trigger="curiosity",
        question="What makes a reply feel natural?",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=50, wall_ms=1000, usd=0.1),
    )
    found = loop.search_and_ingest(question_id=qid, query="direct answers", max_tokens=10, max_usd=0.01)
    assert found["ok"] and found["evidence"]
    relation = RelationLayer(ctx)
    persona = relation.update_persona(
        attribute="likes_direct", value="direct", evidence_refs=found["evidence"], confidence=0.8
    )
    outreach = relation.proactive_outreach(
        trigger_type="unstated_intent",
        evidence_refs=found["evidence"],
        urgency=0.6,
        reach_budget_ref="lease-reach",
    )
    rendered = relation.render(
        semantic_content="Here is a direct answer with care.", emotion_label="calm", style="short"
    )
    flags = relation.audit_style(rendered["response_id"], "Here is the direct answer you asked for.")
    report = DiversityGate().check(
        "The sky looks blue because shorter wavelengths scatter more; "
        "although violet scatters more too, our eyes are less sensitive to it. "
        "Does that answer your question?"
    )
    print("persona version:", persona["version"])
    print("proactive decision:", outreach["decision"], "tier:", outreach["tier"])
    print("rendered boundary ok:", rendered["boundary_check"])
    print("style flags:", flags)
    print("diversity passed:", report.passed, report.to_dict())
    print("events:", json.dumps([e.event_type for e in ctx.store.events], ensure_ascii=False))
    return 0 if ctx.store.verify() and report.passed else 1


def retrieval_result():
    return RetrievalResult(
        source_uri="mock://kb/1",
        source_type="mock-web",
        content="direct answers help",
        claim="direct answers help",
    )


if __name__ == "__main__":
    raise SystemExit(main())
