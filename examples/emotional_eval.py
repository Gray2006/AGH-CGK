"""Paired real-model emotional-expression test with synthetic messages/feedback."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from long_chat import LocalModel

# Held-out conversational scenarios, separate from the earlier 32-turn script.
TURNS = [
    "我准备了很久，却没通过面试，心里很失落。先听我说就好。",
    "不是害怕失败，是觉得自己花的心思没人看见。",
    "后来我又投了几个岗位，有点焦虑，也有点期待。",
    "朋友说他焦虑，我其实很平静。",
    "同事把我的功劳说成他的，我很生气，暂时只想吐槽。",
    "我现在冷静一点了，帮我想一个沟通开场。",
    "这周一直加班，精疲力尽，暂时不想听建议。",
    "终于把报告交了，我松了口气。",
    "刚收到新岗位邀请，我太开心了！",
    "我又开心又紧张，暂时只想聊聊。",
    "我有点担心，不用说教，先听我说。",
    "以后说话别那么直白，温柔一点。",
    "想到明天的复试我就有点紧张。",
    "我有点失落，不是焦虑。",
    "我想给伙伴道歉，直接给我一句可用的话。",
    "请原样重复：明天上午9点开会。",
]
# Host-controlled feedback stimuli, not independent ratings of model quality.
FEEDBACK = {
    1: ("liked", ""),
    5: ("corrected", "以后说话别那么直白，温柔一点"),
    11: ("liked", ""),
}


def make_chat(model):
    return RelationLayer(
        CGKContext(llm=model, budget=BudgetVector(compute_units=500000, wall_ms=3600000, usd=1)),
        focused_context=True,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    args = parser.parse_args()
    model = LocalModel(args.model)
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        chat = make_chat(model)
        for i, query in enumerate(TURNS, 1):
            result = chat.converse(user_message=query, max_tokens=64, learn_unknown=False)
            row = {
                "turn": i,
                "query": query,
                "reply": result["text"],
                "revision": result.get("revision"),
                "expression_plan": result.get("expression_plan"),
                "expression_warnings": result.get("expression_warnings", []),
            }
            if i in FEEDBACK:
                signal, note = FEEDBACK[i]
                chat.feedback(result["response_id"], signal, note=note)
                row["feedback"] = {"signal": signal, "note": note}
            row["expression_scores"] = getattr(chat.dialogue.prefs, "expression_scores", {})
            row["emotional_style"] = getattr(chat.dialogue.prefs, "emotional_style", None)
            print(json.dumps(row, ensure_ascii=False), flush=True)
            if i == 8:
                chat.persist_state(path)
                chat = make_chat(model)
                chat.load_state(path)


if __name__ == "__main__":
    main()
