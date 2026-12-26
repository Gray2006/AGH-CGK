"""Actual local-model initiative probe, with simulated clock and local-only message transport."""

import argparse
import json
from dataclasses import replace
from tempfile import TemporaryDirectory

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, HOUR, AutonomyPolicy
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from autonomous_agent import make_kernel
from long_term_eval import LargerLocalModel


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("model")
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--deepseek-direct", action="store_true", help="local R1 diagnostic direct-answer mode")
    args = p.parse_args()
    if args.deepseek_direct:
        from deepseek_eval import DeepSeekLocalModel

        model = DeepSeekLocalModel(args.model, args.threads, direct=True)
    else:
        model = LargerLocalModel(args.model, args.threads)
    clock = FakeClock(20_000 * DAY + 12 * HOUR)
    ctx = CGKContext(clock=clock, llm=model, budget=BudgetVector(compute_units=100_000, wall_ms=3_600_000, usd=1))
    policy = AutonomyPolicy(
        enabled=True, outreach_enabled=True, research_daily=0, contextual_outreach=True, affect_outreach=True
    )
    captured = []

    def send(key, message):
        captured.append({"id": key, "body": message})
        return True

    def tick(kernel, step, context=ctx):
        before = (model.calls, model.total_in, model.total_out, len(captured))
        result = kernel.tick(context)
        print(
            json.dumps(
                {
                    "step": step,
                    **result,
                    "model_calls": model.calls - before[0],
                    "input_tokens": model.total_in - before[1],
                    "output_tokens": model.total_out - before[2],
                    "messages": captured[before[3] :],
                    "draft": getattr(model, "last_text", "") if model.calls > before[0] else None,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )

    with TemporaryDirectory() as directory:
        k = make_kernel(directory, policy=policy, send=send)
        chat = RelationLayer(ctx, cognitive_kernel=k, skill_store=k.skill_store)
        chat.converse(
            user_message="我明天要面试，有点准备不充分。", reply_text="先看看还需要准备的部分。", learn_unknown=False
        )
        clock.advance(2 * HOUR)
        tick(k, "before_recent_event_due")
        clock.advance(28 * HOUR)
        k = make_kernel(directory, policy=policy, send=send)
        tick(k, "personal_event_after_restart")
        clock.advance(HOUR)
        tick(k, "user_has_not_replied")
        clock.advance(DAY)
        k.note_user_activity(ctx, "面试已经结束了。")
        k.note_internal_event(ctx, signal="curiosity", topic_key="curiosity")
        clock.advance(2 * HOUR)
        tick(k, "internal_curiosity_without_research_update")
        clock.advance(25 * HOUR)
        k.note_user_activity(ctx, "今天的事情忙完了。")
        k.note_public_update(ctx, topic_key="architecture", source_ref="fixture-confirmed-public-update-1")
        clock.advance(10 * HOUR)
        k = make_kernel(directory, policy=policy, send=send)
        tick(k, "host_confirmed_public_update")
        # A separate simulated user/session: ordinary automatic research receives no evidence,
        # causing uncertainty and curiosity without a host manually choosing an outreach action.
        with TemporaryDirectory() as second:
            second_clock = FakeClock(20_010 * DAY + 12 * HOUR)
            ctx2 = CGKContext(
                clock=second_clock, llm=model, budget=BudgetVector(compute_units=100_000, wall_ms=3_600_000, usd=1)
            )
            k2 = make_kernel(second, policy=replace(policy, research_daily=1), send=send)
            k2.retriever = MockRetriever([])
            k2.note_user_activity(ctx2)
            tick(k2, "automatic_research_without_evidence", ctx2)
            second_clock.advance(2 * HOUR)
            tick(k2, "automatic_affect_curiosity", ctx2)
        print(
            json.dumps(
                {
                    "summary": {
                        "model_calls": model.calls,
                        "input_tokens": model.total_in,
                        "output_tokens": model.total_out,
                        "transport_count": len(captured),
                        "transport": "simulated local list; no real user contact",
                    }
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
