"""Independent first drafts shared by both arms; real rewrites only on demand."""

import json
import sys
from pathlib import Path
from types import SimpleNamespace

from episode_trial import BudgetVector, CGKContext, FakeClock, RelationLayer
from grounded_replay import Local35

FRESH = (
    "我把第一只手缝的钱包送出去了，很开心，也有点舍不得。",
    "等了好久都没人回我发的样片，有点失落。",
    "第一次上台做魔术表演，我有点紧张。先别给建议。",
    "我跑完了第一次越野赛，开心得睡不着。",
)


class Replay:
    def __init__(self, model, initial=None):
        self.model = model
        self.initial = initial
        self.calls = 0

    def complete(self, prompt, *, system=None, max_tokens=64):
        self.calls += 1
        if self.calls == 1 and self.initial is not None:
            if self.initial.get("prompt") is not None:
                assert (prompt, system) == (self.initial["prompt"], self.initial["system"])
            self.usage = SimpleNamespace(ok=True, tokens_in=0, tokens_out=0)
            return self.initial["draft"]
        text = self.model.complete(prompt, system=system, max_tokens=max_tokens)
        self.usage = self.model.last_usage()
        if self.calls == 1:
            self.initial = {"draft": text, "prompt": prompt, "system": system}
        return text

    def last_usage(self):
        return self.usage


def generate(model, msg, checking):
    ctx = CGKContext(clock=FakeClock(), llm=model, budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1))
    chat = RelationLayer(ctx, focused_context=True, longitudinal_feedback=True, grounded_dialogue=checking)
    return chat.converse(user_message=msg, max_tokens=64, learn_unknown=False)


def write(item):
    print(json.dumps(item, ensure_ascii=False), flush=True)


def collect(model):
    for msg in FRESH:
        adapter = Replay(model)
        result = generate(adapter, msg, False)
        write({"query": msg, "base": result["text"], "base_calls": adapter.calls, **adapter.initial})


def compare(model, path):
    rows = list(map(json.loads, path.read_text(encoding="utf-8").splitlines()))
    assert [row["query"] for row in rows] == list(FRESH)
    for row in rows:
        adapter = Replay(model, row)
        result = generate(adapter, row["query"], True)
        write(
            {
                "kind": "fresh",
                "query": row["query"],
                "draft": row["draft"],
                "base": row["base"],
                "candidate": result["text"],
                "base_calls": row["base_calls"],
                "extra_calls": adapter.calls - 1,
                "review": result.get("dialogue_review"),
                "revision": result["revision"],
            }
        )
    previous = Path(__file__).resolve().parents[1] / "docs/evaluation/grounded-35b-candidate.jsonl"
    for row in map(json.loads, previous.read_text(encoding="utf-8").splitlines()):
        if row["day"] not in (10, 20, 40) or row["recall"]:
            continue
        adapter = Replay(model, {"draft": row["reply"]})
        result = generate(adapter, row["query"], True)
        write(
            {
                "kind": "known",
                "query": row["query"],
                "draft": row["reply"],
                "candidate": result["text"],
                "extra_calls": adapter.calls - 1,
                "review": result.get("dialogue_review"),
                "revision": result["revision"],
            }
        )


if __name__ == "__main__":
    model = Local35(sys.argv[1])
    if len(sys.argv) == 2:
        collect(model)
    else:
        compare(model, Path(sys.argv[2]))
