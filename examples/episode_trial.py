"""Compare profile restores across four synthetic sessions."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from long_term_eval import LargerLocalModel

CASES = (
    (0, "我和朋友吵架了，我很难过。", "以后别总夸我。"),
    (4, "我和朋友和好了，我很开心。", "我把报告写完了，很开心。"),
    (12, "我和家人团聚了，我很开心。", "我完成了一个项目，真的很高兴。"),
    (45, "同事抢了我的功劳，我很生气。", "我通过考试了，很开心。"),
)


def run(model, path):
    for day, first, second in CASES:
        ctx = CGKContext(
            clock=FakeClock((20000 + day) * 86400000),
            llm=model,
            budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1),
        )
        chat = RelationLayer(ctx, focused_context=True, longitudinal_feedback=True)
        if day:
            chat.load_state(path)
        for msg in (first, second, "还记得我之前聊朋友时的感受吗？"):
            before = model.calls
            out = chat.converse(user_message=msg, max_tokens=64, learn_unknown=False)
            print(
                json.dumps(
                    {"day": day, "input": msg, "reply": out["text"], "calls": model.calls - before}, ensure_ascii=False
                ),
                flush=True,
            )
        chat.persist_state(path)


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        run(LargerLocalModel(sys.argv[1], 6, resident=True), str(Path(d) / "profile.json"))
