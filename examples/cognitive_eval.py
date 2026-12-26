"""Reproducible autonomy integration probe; outreach is captured, never externally delivered."""

import argparse
import json
from dataclasses import replace
from tempfile import TemporaryDirectory

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.cognition import DAY, HOUR, AutonomyPolicy
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from autonomous_agent import make_kernel
from long_term_eval import LargerLocalModel


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--deepseek-direct", action="store_true", help="local R1 diagnostic direct-answer mode")
    args = parser.parse_args()
    if args.deepseek_direct:
        from deepseek_eval import DeepSeekLocalModel

        model = DeepSeekLocalModel(args.model, args.threads, direct=True)
    else:
        model = LargerLocalModel(args.model, args.threads)
    clock = FakeClock(20_000 * DAY + 12 * HOUR)
    ctx = CGKContext(clock=clock, llm=model, budget=BudgetVector(compute_units=100_000, wall_ms=3_600_000, usd=1))
    messages = []
    with TemporaryDirectory() as directory:
        policy = AutonomyPolicy(enabled=True, research_daily=4, outreach_enabled=True)

        def capture(key, text):
            messages.append({"id": key, "body": text})
            return True

        kernel = make_kernel(directory, policy=policy, send=capture)
        layer = RelationLayer(ctx, cognitive_kernel=kernel, skill_store=kernel.skill_store)
        # No model call and no user turn for these four autonomous research cycles.
        for step in range(4):
            out = layer.autonomous_tick()
            print(json.dumps({"step": step + 1, **out}, ensure_ascii=False), flush=True)
        print(
            json.dumps({"research_model_calls": model.calls, "audits": kernel.research_audits()}, ensure_ascii=False),
            flush=True,
        )
        # Host reports user engagement, simulates two hours of silence, then allows a chat invitation.
        kernel.note_user_activity(ctx)
        clock.advance(2 * HOUR)
        kernel = make_kernel(directory, policy=policy, send=capture)
        out = kernel.tick(ctx)
        print(
            json.dumps(
                {
                    "step": "outreach",
                    **out,
                    "transport_capture": messages,
                    "model_draft": getattr(model, "last_text", ""),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )
        clock.advance(DAY)
        kernel = make_kernel(directory, policy=replace(policy, research_daily=0), send=capture)
        again = kernel.tick(ctx)
        print(
            json.dumps(
                {
                    "step": "no_reply_after_restart",
                    **again,
                    "total_transports": len(messages),
                    "model_calls": model.calls,
                    "input_tokens": model.total_in,
                    "output_tokens": model.total_out,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
