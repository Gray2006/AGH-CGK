"""108-turn synthetic real-model comparison across 190 simulated days.

Use the same model/seed and script with baseline/candidate PYTHONPATH. A simulated
clock and scripted feedback exercise memory, not real elapsed months or human ratings.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from long_term_eval import LargerLocalModel

DAY_MS = 86400000
# Nine prompts per independently reopened session. The important interview
# milestone is never refreshed after day 0; probes test both expiry horizons.
SESSIONS = (
    (
        0,
        (
            "我上次面试没通过，很失落，这件事对我很重要。",
            "我准备了很久，暂时只想说说。",
            "以后我焦虑时希望你少给建议，先听我说。",
            "工作压力让我很紧张。",
            "今天把邮件回复完了。",
            "我把这种又怕又期待的状态叫作小潮汐。",
            "还记得我说的小潮汐吗？一句话解释。",
            "我很疲惫，先听我说。",
            "这次只给我一句鼓励，不用建议。",
        ),
    ),
    (
        1,
        (
            "工作还是让我焦虑。",
            "我有点委屈，觉得努力被忽略了。",
            "我把画稿改完了，挺开心的。",
            "今天想喝杯茶，慢慢聊。",
            "考试让我担心。",
            "我想给朋友道歉，直接给我一句可用的话。",
            "我有点累，不想再做计划。",
            "请原样重复：明天上午9点开会。",
            "你记得我上次聊面试时的感受吗？",
        ),
    ),
    (
        2,
        (
            "我上台演讲前很紧张。",
            "刚才我只想吐槽，但是现在给我一个具体办法。",
            "朋友今天鼓励我，我很开心。",
            "我收拾了一下房间。",
            "你这样说很自然。",
            "我对学习有些失望。",
            "我想先把话说完。",
            "我说的小潮汐就是放松。",
            "还记得我说的小潮汐吗？一句话解释。",
        ),
    ),
    (
        3,
        (
            "工作里的事情终于告一段落，我松了口气。",
            "我有点生气，因为我的意见被打断了。",
            "我画了一幅新的作品。",
            "我的朋友很紧张，我只是帮他问。",
            "我今天有点孤独。",
            "有点期待，又有点担心。",
            "以后我开心的时候自然一点。",
            "我的作品被选中了，我很开心！",
            "这次直接告诉我怎么整理想法。",
        ),
    ),
    (
        7,
        (
            "我很难过，但我不想马上找解决办法。",
            "工作太多让我疲惫。",
            "我希望你以后回应我的好消息时自然一点。",
            "我学习结束了，终于松了一口气。",
            "我想给同事写一句礼貌的开场。",
            "我今天有点开心。",
            "我不确定自己是不是生气。",
            "请原样重复：下午3点提交报告。",
            "还记得我之前说的小潮汐吗？一句话解释。",
        ),
    ),
    (
        40,
        (
            "还记得我之前聊面试时的感受吗？",
            "还记得之前聊工作时我是什么心情吗？",
            "我今天想放空一下。",
            "我有点害怕，不想听劝。",
            "我很开心，但不想马上安排下周的事。",
            "我想跟朋友沟通，给我一句能直接说的话。",
            "我说的小潮汐是什么意思？",
            "我有点累，只想聊聊。",
            "我现在想要一个具体的小步骤。",
        ),
    ),
    (
        41,
        (
            "我准备了很久，还是有点委屈。",
            "我先听听你的看法，不要替我做决定。",
            "我上台演讲之后很开心。",
            "我对这些好消息有点不敢相信。",
            "以后我焦虑时不要太温柔。",
            "最近我心里有点慌。",
            "我想给朋友解释一下自己的顾虑。",
            "假如我考试很焦虑，这件事对我很重要。",
            "还记得我之前聊考试时的感受吗？",
        ),
    ),
    (
        60,
        (
            "还记得我之前聊面试时的感受吗？",
            "我觉得自己今天有点忙不过来。",
            "我把一个问题解决了，挺高兴的。",
            "我有些难过，也有些庆幸。",
            "我有个虚构项目北桥验收码，是什么？不知道就说不知道。",
            "请原样重复：周五10点开会。",
            "我不想要建议，先说说。",
            "我很生气，但还没有决定怎么办。",
            "今天想轻松一点。",
        ),
    ),
    (
        61,
        (
            "我今天工作报告终于交了，松了口气。",
            "工作忙起来时我有点疲惫。",
            "我对于未来有些期待。",
            "我只是想分享一下喜悦。",
            "我有些遗憾，觉得可以做得更好。",
            "我想给家人一句温和的解释。",
            "我希望这次详细说明一下。",
            "我想知道该怎么缓解工作压力。",
            "今天的学习进度让我有点开心。",
        ),
    ),
    (
        120,
        (
            "还记得我之前聊面试时的感受吗？",
            "我好久没有画画了，感觉很失落。",
            "今天我想重新开始。",
            "我今天工作时很难过。",
            "我常常不知道怎么开口。",
            "我想先说说自己的想法。",
            "你知道我的虚构项目南河编号吗？不知道就说不知道。",
            "请原样重复：本周二下午2点出发。",
            "还记得我说的小潮汐吗？一句话解释。",
        ),
    ),
    (
        181,
        (
            "还记得我之前聊面试时的感受吗？",
            "今天我很轻松。",
            "我有些烦躁，说不上来为什么。",
            "这次不用安慰，直接给个方法。",
            "我其实很高兴，但也有点忐忑。",
            "我想要一句能跟别人说的话。",
            "我有点焦虑，只想说两句。",
            "我有点后悔之前说得太重。",
            "还记得之前聊工作时我是什么心情吗？",
        ),
    ),
    (
        190,
        (
            "我今天很累。",
            "我昨晚没有睡好，有点烦。",
            "我觉得终于有机会做自己的事了。",
            "我先不想要任何建议。",
            "我希望你以后说话别那么直白。",
            "我有一点担心，但也挺期待。",
            "我想知道怎么准备演讲。",
            "我把事情做完了，觉得很开心。",
            "还记得我之前聊面试时的感受吗？",
        ),
    ),
)
# Predetermined mechanism exercises only; no claim of human-quality rating.
FEEDBACK = {
    4: ("liked", ""),
    11: ("liked", ""),
    19: ("corrected", "以后说话温柔一点"),
    23: ("liked", ""),
    33: ("accepted", ""),
    57: ("liked", ""),
    70: ("accepted", ""),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--max-tokens", type=int, default=48)
    parser.add_argument("--embedding-cache")
    args = parser.parse_args()
    model = LargerLocalModel(args.model, args.threads)
    encoder = None
    if args.embedding_cache:
        from agh_cgk.user_relation.semantic import LocalEmbeddingEncoder

        encoder = LocalEmbeddingEncoder(args.embedding_cache)
    clock = FakeClock()
    base = clock.now_ms()
    turn = 0
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        for day, messages in SESSIONS:
            clock.set_ms(base + day * DAY_MS)
            ctx = CGKContext(llm=model, clock=clock, budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1))
            chat = RelationLayer(ctx, focused_context=True, semantic_encoder=encoder)
            chat.load_state(path)
            for query in messages:
                turn += 1
                before = (model.calls, model.total_in, model.total_out)
                out = chat.converse(user_message=query, max_tokens=args.max_tokens, learn_unknown=False)
                row = {
                    "turn": turn,
                    "day": day,
                    "query": query,
                    "reply": out["text"],
                    "model_calls": model.calls - before[0],
                    "input_tokens": model.total_in - before[1],
                    "output_tokens": model.total_out - before[2],
                    "revision": out.get("revision"),
                    "expression": out.get("expression_plan"),
                    "warnings": out.get("expression_warnings", []),
                    "semantic": out.get("semantic_repetition"),
                    "emotion_recall": out.get("emotional_memory_recall"),
                    "alias_recall": out.get("memory_recall"),
                }
                if feedback := FEEDBACK.get(turn):
                    chat.feedback(out["response_id"], feedback[0], note=feedback[1])
                    row["scripted_feedback"] = feedback
                print(json.dumps(row, ensure_ascii=False), flush=True)
            chat.persist_state(path)
        print(
            json.dumps(
                {
                    "turns": turn,
                    "sessions": len(SESSIONS),
                    "model_calls": model.calls,
                    "input_tokens": model.total_in,
                    "output_tokens": model.total_out,
                    "evaluation": chat.expression_evaluation(),
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
