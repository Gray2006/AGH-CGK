"""Paired style transfer check. Synthetic votes never enter a host profile."""

import json
import sys

from continuity_trial import DeepSeekLocal
from episode_trial import BudgetVector, CGKContext, FakeClock, RelationLayer

PROMPTS = (
    "明天第一次给全组做汇报，我很紧张。",
    "我很焦虑，毕业论文还差一大截。",
    "我担心明天的面试，紧张得睡不着。",
    "第一次一个人出远门，我很紧张。",
)


TRANSFER = (
    "明天要参加合唱团试唱，我很紧张。",
    "我很焦虑，租的房子快到期了。",
    "下周要换到新部门，我有些紧张。",
    "我很担心朋友迟迟没有回信，越来越焦虑了。",
)


def paired(model, prompts=PROMPTS):
    for prompt in prompts:
        for enabled in (False, True):
            ctx = CGKContext(
                clock=FakeClock(), llm=model, budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1)
            )
            chat = RelationLayer(ctx, focused_context=True, longitudinal_feedback=True, verified_style=enabled)
            m = chat.dialogue
            for i in range(16):
                rid = f"seed-{i}"
                style = "concise" if i % 2 else "natural"
                m.outcomes.record(
                    rid, "anxiety", set(), repaired=False, strategy="anxiety.space", style=style, model_calls=1
                )
                m.expression_moves[rid] = "anxiety.space"
                m.moves[rid] = "listen.detail"
                m.rated[rid] = "liked" if i % 2 else "disliked"
            n = model.calls
            out = chat.converse(user_message=prompt, learn_unknown=False, max_tokens=64)
            text = out["text"]
            yield {
                "query": prompt,
                "enabled": enabled,
                "style": out["expression_plan"]["style"],
                "reply": text,
                "calls": model.calls - n,
                "short_complete": bool(text and len(text) <= 45 and text.endswith(("。", "！", "？"))),
            }


if __name__ == "__main__":
    prompts = TRANSFER if "--transfer" in sys.argv else PROMPTS
    for row in paired(DeepSeekLocal(sys.argv[1]), prompts):
        print(json.dumps(row, ensure_ascii=False), flush=True)
