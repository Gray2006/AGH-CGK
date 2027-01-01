from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer


def make(llm=None, enabled=True):
    return RelationLayer(
        CGKContext(
            llm=llm or MockLLM(), clock=FakeClock(), budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10)
        ),
        progress_preferences=enabled,
        grounded_dialogue=True,
        focused_context=True,
    )


if __name__ == "__main__":
    r = make()
    for x in ["以后项目进展汇报时先说做了什么", "以后项目进展汇报时先说还卡在哪", "仅在展会汇报时先说做了什么"]:
        print(r.converse(user_message=x, learn_unknown=False, retry_repetition=False)["progress_preference_status"])
    print(r._progress_preferences, r.ctx.store.verify())
