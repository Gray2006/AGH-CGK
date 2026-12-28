"""Task continuity probe. Synthetic data only."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from continuity_trial import DeepSeekLocal
from episode_trial import BudgetVector, CGKContext, FakeClock, RelationLayer
from long_term_eval import LargerLocalModel

CASES = (
    (0, "我打算和朋友一起学陶艺，因为想放松。", "还记得我为什么想学陶艺吗？"),
    (5, "我准备和同事一起做播客，因为想练习表达。", "我打算和谁一起做播客？"),
    (12, "更正一下，我打算和家人一起学陶艺，因为想陪家人。", "我打算和谁一起学陶艺？"),
    (22, "我已经开始学陶艺了。", "我的学陶艺计划到哪一步了？"),
    (40, "我暂时搁置做播客了。", "还记得我为什么想学陶艺吗？"),
    (65, "我已经完成学陶艺了。", "我的做播客计划到哪一步了？"),
)


def run(model, path):
    for day, first, second in CASES:
        ctx = CGKContext(
            clock=FakeClock((20000 + day) * 86400000),
            llm=model,
            budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1),
        )
        chat = RelationLayer(ctx, focused_context=True, longitudinal_feedback=True, open_memory=True)
        if hasattr(chat, "goal_memory"):
            chat.goal_memory = True
        if day:
            chat.load_state(path)
        for msg in (first, second):
            n = model.calls
            out = chat.converse(user_message=msg, max_tokens=64, learn_unknown=False)
            print(
                json.dumps(
                    {"day": day, "query": msg, "reply": out["text"], "calls": model.calls - n}, ensure_ascii=False
                ),
                flush=True,
            )
        chat.persist_state(path)


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        model = LargerLocalModel(sys.argv[1], 6, resident=True) if "--qwen" in sys.argv else DeepSeekLocal(sys.argv[1])
        run(model, str(Path(d) / "profile.json"))
