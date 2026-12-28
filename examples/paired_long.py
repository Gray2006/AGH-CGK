"""Offline synthetic length discovery, without feeding experimental scores to production."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.user_relation.paired import PairedTrial
from episode_trial import BudgetVector, CGKContext, FakeClock, RelationLayer
from long_term_eval import LargerLocalModel

SCENES = (
    ("下周第一次带队去野外采样，我很紧张。", "采样"),
    ("我有点焦虑，给画展借的灯还没到。", "灯"),
    ("明天要给奶奶剪头发，我怕剪坏了，很紧张。", "剪"),
    ("明早第一次直播修钟，我很紧张。", "钟"),
    ("我很紧张，第一次当婚礼司仪。", "婚"),
    ("我很焦虑，剧场的布景还没搭完。", "布景"),
    ("明天要独自驾驶帆船，我很紧张。", "船"),
    ("我很担心寄出去的手稿丢了，越想越焦虑。", "手稿"),
)


def discover():
    root = Path(__file__).resolve().parents[1] / "docs/evaluation"
    examples = []
    for group in ("before", "transfer"):
        for row in map(json.loads, (root / f"style-16b-{group}.jsonl").read_text(encoding="utf-8").splitlines()):
            if row["enabled"]:
                examples.append((row["query"], row["reply"], row["short_complete"]))
    # Prior probe has only three short candidates. Include a separate synthetic calibration example.
    examples.append(("轮到我上台了，有点紧张。", "上台前最让你紧张的是哪一刻？", True))
    return PairedTrial(examples)


def run(model, d):
    trial = discover()

    class Shadow:
        def complete(self, prompt, *, system=None, max_tokens=64):
            return model.complete(prompt, system=(system or "") + trial.instruction(), max_tokens=max_tokens)

        def last_usage(self):
            return model.last_usage()

    for i, (msg, anchor) in enumerate(SCENES):
        for enabled in (False, True):
            ctx = CGKContext(
                clock=FakeClock((20000 + 10 * i) * 86400000),
                llm=Shadow() if enabled else model,
                budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1),
            )
            chat = RelationLayer(ctx, focused_context=True, longitudinal_feedback=True)
            path = Path(d) / str(enabled)
            if i:
                chat.load_state(path)
            before = model.calls
            out = chat.converse(user_message=msg, max_tokens=64, learn_unknown=False)
            chat.persist_state(path)
            text = out["text"]
            print(
                json.dumps(
                    {
                        "day": i * 10,
                        "query": msg,
                        "candidate": enabled,
                        "reply": text,
                        "calls": model.calls - before,
                        "anchored": anchor in text,
                        "short_complete": len(text) <= 45 and text.endswith(("。", "！", "？")),
                    },
                    ensure_ascii=False,
                ),
                flush=True,
            )


if __name__ == "__main__":
    with TemporaryDirectory() as d:
        run(LargerLocalModel(sys.argv[1], 6, resident=False), d)
