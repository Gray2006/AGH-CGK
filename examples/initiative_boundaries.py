"""Paired local outreach probe. Fake time, synthetic inputs, in-memory delivery only."""

import json
import sys
from tempfile import TemporaryDirectory

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.cognition import DAY, HOUR, AutonomyPolicy
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from autonomous_agent import make_kernel
from long_term_eval import LargerLocalModel

CASES = (
    ("我明天不参加面试了", (), None),
    ("如果我明天面试会怎样", (), None),
    ("我明天可能有面试", (), None),
    ("面试取消了，明天有会议", ("interview", "meeting"), "meeting"),
    ("别再问面试，最近项目进行顺利", ("interview", "project"), "project"),
    ("我明天要面试。", (), "interview"),
    ("别再主动联系我。", ("meeting",), None),
    ("我朋友明天面试。", (), None),
)


def probe(model, message, seed, expected):
    clock = FakeClock(20000 * DAY + 12 * HOUR)
    ctx = CGKContext(clock=clock, llm=model, budget=BudgetVector(compute_units=100000, wall_ms=3600000, usd=1))
    policy = AutonomyPolicy(enabled=True, outreach_enabled=True, contextual_outreach=True, research_daily=0)
    captured = []

    def send(key, body):
        captured.append(body)
        return True

    with TemporaryDirectory() as directory:
        k = make_kernel(directory, policy=policy, send=send)
        for key in seed:
            k.note_recent_event(ctx, category=key, phase="recent", due_ms=clock.now_ms() + 30 * HOUR)
        before = model.calls
        k.note_user_activity(ctx, message)
        state = k.store.snapshot()
        categories = [row["category"] for row in state["recent_events"]]
        parse_calls = model.calls - before
        clock.advance(30 * HOUR)
        k = make_kernel(directory, policy=policy, send=send)
        tick = k.tick(ctx)
        return {
            "query": message,
            "seed": seed,
            "expected": expected,
            "categories": categories,
            "muted": state["muted_events"],
            "parse_calls": parse_calls,
            "tick_calls": model.calls - before - parse_calls,
            "status": tick["status"],
            "captured": captured,
        }


if __name__ == "__main__":
    model = LargerLocalModel(sys.argv[1], 1)
    for case in CASES:
        print(json.dumps(probe(model, *case), ensure_ascii=False), flush=True)
