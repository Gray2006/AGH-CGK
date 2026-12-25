"""Real application examples: dialogue + emotion/expression applied through CGK.

These are offline, deterministic runs (no model, no token spend). Each scene shows
what the code actually returns: semantic content in -> humanized text, emotion label,
expression policy and whether the boundary check passed.
"""

from __future__ import annotations

import json

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal

SCENES = [
    {
        "id": "s1_debug_failure",
        "label": "用户说：又挂了，改了三遍都没好",
        "appraisal": Appraisal(goal_congruence=0.15, agency="circumstance", controllability=0.2, certainty=0.8),
        "style": "short",
        "semantic_content": (
            "The build fails at test_parse_empty_input because the function returns None on an empty list."
        ),
    },
    {
        "id": "s2_good_news",
        "label": "用户说：终于过了，全绿！",
        "appraisal": Appraisal(goal_congruence=0.9, agency="other", certainty=0.9),
        "style": "short",
        "semantic_content": "All 254 tests pass. The fix also removed 120 lines of duplicated loop code.",
    },
    {
        "id": "s3_wrong_me",
        "label": "用户指出：你刚才判断错了",
        "appraisal": Appraisal(goal_congruence=0.2, agency="self", certainty=0.8),
        "style": "normal",
        "semantic_content": "I read the branch wrong. The failing check was in replay, not in budget.",
    },
    {
        "id": "s4_uncertain",
        "label": "用户问：这个方案靠谱吗？",
        "appraisal": Appraisal(goal_congruence=0.5, certainty=0.2, controllability=0.6),
        "style": "normal",
        "semantic_content": "I am not certain yet. I can verify it against the test suite before you decide.",
    },
    {
        "id": "s5_cjk_concern",
        "label": "用户说：今天被裁了",
        "appraisal": Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.15, certainty=0.85),
        "style": "short",
        "semantic_content": "被裁这件事很突然，先别急着做决定，把手上的补偿和社保确认清楚。",
    },
    {
        "id": "s6_ai_tells",
        "label": "直接输入一段 AI 腔回复",
        "appraisal": None,
        "style": "short",
        "semantic_content": (
            "As an AI language model, it is important to note that the answer is 42. I hope this helps!"
        ),
    },
]


def main() -> int:
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    out: list[dict[str, object]] = []
    for scene in SCENES:
        result = relation.respond(
            semantic_content=scene["semantic_content"],
            intent=scene["id"],
            appraisal=scene["appraisal"],
            style=scene["style"],
        )
        record = {
            "id": scene["id"],
            "user": scene["label"],
            "input": scene["semantic_content"],
            "emotion": result["emotion_label"],
            "plan_moves": [m["move"] for m in (result["plan"] or {}).get("moves", [])],
            "acknowledgement": bool((result["plan"] or {}).get("emotion", {}).get("policy", {}).get("acknowledgement")),
            "text": result["text"],
            "boundary_ok": result["boundary_check"],
            "style_flags": result.get("style_flags", []),
        }
        out.append(record)
        print(json.dumps(record, ensure_ascii=False))
    print(json.dumps({"events": len(ctx.store.events), "verify": ctx.store.verify()}, ensure_ascii=False))
    return 0 if ctx.store.verify() else 1


if __name__ == "__main__":
    raise SystemExit(main())
