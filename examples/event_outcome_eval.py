"""Small real-model integration probe; outcome recall itself uses zero model calls."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from long_term_eval import LargerLocalModel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--threads", type=int, default=4)
    args = parser.parse_args()
    model = LargerLocalModel(args.model, args.threads)
    clock = FakeClock()
    base = clock.now_ms()
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        for day, query in [
            (0, "我上次面试没通过，很失落，这件事对我很重要。"),
            (40, "还记得我上次面试结果吗？"),
            (41, "我这次面试通过了。"),
            (42, "还记得我之前面试的结果吗？"),
            (42, "还记得我之前考试的结果吗？"),
            (222, "还记得我上次面试结果吗？"),
        ]:
            clock.set_ms(base + day * 86400000)
            chat = RelationLayer(
                CGKContext(llm=model, clock=clock, budget=BudgetVector(compute_units=10000, wall_ms=1000000, usd=1)),
                focused_context=True,
                remember_outcomes=True,
            )
            chat.load_state(path)
            before = (model.calls, model.total_in, model.total_out)
            out = chat.converse(user_message=query, max_tokens=48, learn_unknown=False)
            print(
                json.dumps(
                    {
                        "day": day,
                        "query": query,
                        "reply": out["text"],
                        "revision": out.get("revision"),
                        "event_outcome_recall": out.get("event_outcome_recall"),
                        "model_calls": model.calls - before[0],
                        "input_tokens": model.total_in - before[1],
                        "output_tokens": model.total_out - before[2],
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
            chat.persist_state(path)


if __name__ == "__main__":
    main()
