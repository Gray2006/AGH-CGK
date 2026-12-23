"""Demo: exploration cap exhausted -> stopped, no auto top-up, event recorded."""

from __future__ import annotations

from agh.contracts import BudgetVector

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop


def main() -> int:
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    qid = loop.create_question(
        trigger="coverage_gap",
        question="expand until the cap",
        expected_info_gain=0.9,
        exploration_budget=BudgetVector(compute_units=1000, wall_ms=1000, usd=1.0),
    )
    stopped = None
    for _ in range(400):
        res = loop.search_and_ingest(question_id=qid, query="cap", max_tokens=10, max_usd=0.01)
        if not res["ok"]:
            stopped = res
            break
    assert stopped is not None
    exceeded = [e for e in ctx.store.events if e.event_type == "budget.exceeded"]
    print("stopped:", stopped["reason"])
    print("budget.exceeded events:", len(exceeded))
    print("budget unchanged:", ctx.adapter.ledger.budget.compute_units == 1000)
    print("exploration share:", ctx.adapter.cap_share("exploration"))
    return 0 if exceeded else 1


if __name__ == "__main__":
    raise SystemExit(main())
