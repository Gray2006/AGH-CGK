"""中文对话场景示例：通过 CGK 走完 情绪评价 → 情感状态更新 → 对话计划 → 渲染 → 风格审计。

全部离线确定性运行，不调用模型、不消耗 Token。输出为代码真实返回的中文文本。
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
        "semantic_content": "构建在 test_parse_empty_input 失败，因为空列表时函数返回了 None。",
    },
    {
        "id": "s2_good_news",
        "label": "用户说：终于过了，全绿！",
        "appraisal": Appraisal(goal_congruence=0.9, agency="other", certainty=0.9),
        "style": "short",
        "semantic_content": "254 项测试全部通过，顺手还删掉了 120 行重复的循环代码。",
    },
    {
        "id": "s3_wrong_me",
        "label": "用户指出：你刚才判断错了",
        "appraisal": Appraisal(goal_congruence=0.2, agency="self", certainty=0.8),
        "style": "normal",
        "semantic_content": "我刚才看错了分支，真正报错的是重放检查，不是预算。",
    },
    {
        "id": "s4_uncertain",
        "label": "用户问：这个方案靠谱吗？",
        "appraisal": Appraisal(goal_congruence=0.5, certainty=0.2, controllability=0.6),
        "style": "normal",
        "semantic_content": "我现在还不能确定，可以先跑一遍测试再让你决定。",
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
        "semantic_content": "作为一个 AI 助手，需要注意的是，答案是 42。希望这能帮到你！",
    },
]


def main() -> int:
    ctx = CGKContext(clock=FakeClock())
    relation = RelationLayer(ctx)
    for scene in SCENES:
        result = relation.respond(
            semantic_content=scene["semantic_content"],
            intent=scene["id"],
            appraisal=scene["appraisal"],
            style=scene["style"],
        )
        record = {
            "id": scene["id"],
            "quality_warnings": result.get("quality_warnings", []),
            "user": scene["label"],
            "input": scene["semantic_content"],
            "emotion": result["emotion_label"],
            "plan_moves": [m["move"] for m in (result["plan"] or {}).get("moves", [])],
            "acknowledgement": bool((result["plan"] or {}).get("emotion", {}).get("policy", {}).get("acknowledgement")),
            "text": result["text"],
            "boundary_ok": result["boundary_check"],
            "style_flags": result.get("style_flags", []),
        }
        print(json.dumps(record, ensure_ascii=False))
    # 多轮：同一句坏消息重复三次，再看情绪状态如何递进；然后好新闻把状态拉回来
    multi = []
    bad = Appraisal(goal_congruence=0.1, agency="circumstance", controllability=0.2, certainty=0.8)
    good = Appraisal(goal_congruence=0.9, agency="other", certainty=0.9)
    for _ in range(3):
        res = relation.respond(semantic_content="构建又挂了。", appraisal=bad, style="short")
        multi.append(
            {
                "turn": res["affect"]["state"]["turn_index"],
                "emotion": res["emotion_label"],
                "valence": res["affect"]["state"]["valence"],
                "text": res["text"],
            }
        )
    for _ in range(3):
        res = relation.respond(semantic_content="终于全绿了。", appraisal=good, style="short")
        multi.append(
            {
                "turn": res["affect"]["state"]["turn_index"],
                "emotion": res["emotion_label"],
                "valence": res["affect"]["state"]["valence"],
                "text": res["text"],
            }
        )
    print(json.dumps({"multi_turn": multi}, ensure_ascii=False))
    # 学习闭环：对一条回复反馈 liked，开场权重变化；再遇到不懂的词，查一次并入库
    last = relation.respond(
        semantic_content="构建又挂了。",
        appraisal=bad,
        style="short",
    )
    fb = relation.feedback(last["response_id"], "liked", note="就喜欢这种直接的")
    relation.curiosity.lookup = lambda term: [
        {
            "term": term,
            "definition": "情绪颗粒度：区分和描述细微情绪差异的能力。",
            "category": "emotion",
            "source_uri": "mock://dict/granularity",
            "license": "cc0",
            "confidence": 0.8,
        }
    ]
    learned2 = relation.curious_lookup(query="情绪颗粒度是什么意思")
    print(json.dumps({"feedback": fb["signal"], "learned": learned2["learned"]}, ensure_ascii=False))
    # 接入 LLM 的一轮对话：用户消息 -> 推断情绪 -> 可查询不懂的词 -> LLM 按 CGK 状态写语义 -> 润色与审计
    from agh_cgk.adapters.llm import RuleLLM

    ctx2 = CGKContext(clock=FakeClock())
    ctx2.llm = RuleLLM({"又挂了": "构建挂在解析那步，先看空输入分支。"})
    chat = RelationLayer(ctx2)
    reply = chat.converse(user_message="又挂了，改了三遍都没好", style="short")
    print(
        json.dumps(
            {"converse": {"emotion": reply["emotion_label"], "text": reply["text"], "tokens": reply["llm_tokens"]}},
            ensure_ascii=False,
        )
    )
    print(json.dumps({"events": len(ctx.store.events), "verify": ctx.store.verify()}, ensure_ascii=False))
    return 0 if ctx.store.verify() else 1


if __name__ == "__main__":
    raise SystemExit(main())
