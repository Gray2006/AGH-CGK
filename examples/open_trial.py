"""Paired local probe, one process per revision."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from continuity_trial import DeepSeekLocal
from episode_trial import CASES, BudgetVector, CGKContext, FakeClock, RelationLayer


def run(model, path):
    for day, first, second in CASES:
        ctx = CGKContext(
            clock=FakeClock((20000 + day) * 86400000),
            llm=model,
            budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1),
        )
        chat = RelationLayer(ctx, focused_context=True, longitudinal_feedback=True)
        if hasattr(chat, "open_memory"):
            chat.open_memory = True
        if day:
            chat.load_state(path)
        messages = [first, second, "还记得我之前聊朋友时的感受吗？"]
        if day == 0:
            messages.append("请记住，修复老收音机又叫旧物修复，让我很开心。")
        if day == 4:
            messages.append("还记得我做旧物修复时的心情吗？")
        if day == 12:
            messages.append("还记得我修复老收音机时的心情吗？")
        for msg in messages:
            before = model.calls
            out = chat.converse(user_message=msg, max_tokens=64, learn_unknown=False)
            print(
                json.dumps(
                    {
                        "day": day,
                        "input": msg,
                        "reply": out["text"],
                        "calls": model.calls - before,
                        "revision": out.get("revision"),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )
        chat.persist_state(path)


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        run(DeepSeekLocal(sys.argv[1]), str(Path(d) / "profile.json"))
