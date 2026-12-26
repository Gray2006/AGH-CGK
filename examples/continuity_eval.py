"""Measure dialogue continuity with a real local GGUF, using only synthetic inputs."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from long_chat import TURNS, LocalModel


def make_chat(model):
    return RelationLayer(CGKContext(llm=model, budget=BudgetVector(compute_units=500000, wall_ms=3600000, usd=1)))


def answer(chat, message):
    result = chat.converse(user_message=message, max_tokens=40, learn_unknown=False)
    return {
        "query": message,
        "reply": result["text"],
        "revision": result.get("revision", "none"),
        "memory_recall": result.get("memory_recall"),
        "memory_recall_miss": result.get("memory_recall_miss"),
    }


def emit(record):
    print(json.dumps(record, ensure_ascii=False), flush=True)


def controls(model):
    """Unseen alias, redefinition, restart and fresh-profile abstention."""
    prompt = "还记得我说的小潮汐吗？一句话解释。"
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        chat = make_chat(model)
        emit({"control": "teach", **answer(chat, "我把这种有点不安，但也期待的状态叫作小潮汐。")})
        chat.persist_state(path)
        restored = make_chat(model)
        restored.load_state(path)
        emit({"control": "distractor", **answer(restored, "会议刚结束，我准备喝杯水。")})
        emit({"control": "after_restart", **answer(restored, prompt)})
        emit({"control": "redefine", **answer(restored, "我说的小潮汐就是放松")})
        restored.persist_state(path)
        updated = make_chat(model)
        updated.load_state(path)
        emit({"control": "after_redefinition", **answer(updated, prompt)})
        emit({"control": "never_taught", **answer(make_chat(model), prompt)})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--controls-only", action="store_true")
    args = parser.parse_args()
    model = LocalModel(args.model)
    if not args.controls_only:
        chat = make_chat(model)
        rows = []
        for i, message in enumerate(TURNS, 1):
            row = {"turn": i, **answer(chat, message)}
            rows.append(row)
            emit(row)
        counts = Counter(row["reply"] for row in rows)
        emit(
            {
                "summary": {
                    "turns": len(rows),
                    "unique_replies": len(counts),
                    "peak_frequency": max(counts.values()),
                    "exact_echoes": sum(row["query"] == row["reply"] for row in rows),
                    "alias_hits": [
                        row["turn"]
                        for row in rows
                        if row["turn"] in (9, 15, 23, 30)
                        and any(word in row["reply"] for word in ("怕", "不安", "担心", "紧张"))
                        and any(word in row["reply"] for word in ("期待", "盼望", "期盼"))
                    ],
                    "direct_recall_turns": [row["turn"] for row in rows if row["memory_recall"]],
                    "parrot_repaired": sum(row["revision"] == "parrot_repaired" for row in rows),
                    "parrot_unresolved": sum(row["revision"] == "parrot_unresolved" for row in rows),
                }
            }
        )
    controls(model)


if __name__ == "__main__":
    main()
