"""M4 demo: full autonomous learning loop with mock retrieval, zero real tokens."""

from __future__ import annotations

import json

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.replay import reduce_events, state_digest
from agh_cgk.loop import CGKContext, LearningLoop


def main() -> int:
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    result = loop.run_mock_learning_cycle()
    state = reduce_events(ctx.store.events)
    print("ok:", result["ok"])
    print("question:", result["question_id"], "new question:", result["new_question_id"])
    print("evidence:", result["search"]["evidence"])
    print("winner:", result["winner"])
    print("promoted:", result["promoted"]["promoted"], "rolled_back_version:", result["rolled_back"]["to_version"])
    print("events:", len(ctx.store.events), "digest:", state_digest(state))
    print("replay check mismatches:", ctx.store.check_recorded_digests())
    print("purpose caps:", ctx.adapter.diagnostics()["caps"])
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] and not ctx.store.check_recorded_digests() else 1


if __name__ == "__main__":
    raise SystemExit(main())
