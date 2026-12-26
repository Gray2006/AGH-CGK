"""Paired real local model evaluation of affective expression; synthetic turns only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from long_term_eval import LargerLocalModel

SESSIONS = (
    (
        "我终于考过了，可突然觉得有点空落落的。",
        "之前每天都在复习，今天结束以后反而不知道做什么了。",
        "我只是想聊聊，不想急着找下一件事做。",
        "刚才我有点失落，但现在觉得释然了。",
        "我想跟朋友说说这个感受，帮我写一句自然的开场。",
        "我很庆幸当初没有放弃，也有点自豪。",
        "谢谢你愿意听我说。",
        "请原样重复：明天上午9点参加会议。",
    ),
    (
        "我昨天说话太重了，觉得特别愧疚。",
        "又后悔又不敢开口，怕朋友觉得我是故意的。",
        "先听我说，别给建议。",
        "但现在给我一个具体的道歉方法。",
        "我觉得刚才的场面有点尴尬。",
        "以后我尴尬的时候请你少给建议，先听我说。",
        "想起之前那件事还是觉得尴尬。",
        "我其实很平静，不是焦虑。",
    ),
    (
        "我很羡慕朋友得到了那个机会，却也真心替她开心。",
        "我不是嫉妒，就是有点遗憾自己没有试一试。",
        "我一直不敢报名，现在反而有点期待。",
        "我朋友说他很焦虑，我觉得他可能只是需要休息。",
        "我很惊讶他真的做到了。",
        "我有些感动，多亏同事陪我把工作做完。",
        "我也想试试看，不过有点担心。",
        "这次直接告诉我怎么开始。",
    ),
    (
        "我讲了自己的想法，却被同事打断了，有点窝火。",
        "我觉得很委屈，只想吐槽。",
        "我很疲惫，也有点烦躁。",
        "之前一直担心，不过现在已经松了口气。",
        "我很感谢他愿意和我道歉。",
        "今天又收到一封好消息，我太开心了。",
        "我有点五味杂陈，不知道怎么形容。",
        "我想先安静一下，不用马上问我问题。",
    ),
    (
        "离开原来的城市之后，心里有点舍不得。",
        "偶尔觉得很孤单，但同时也挺享受自己的时间。",
        "我完成了一件拖了很久的事情，突然有些欣慰。",
        "我有些迷茫，不确定下一步怎么选。",
        "不是难过，就是感觉有点空落落的。",
        "以后我焦虑时希望你少给建议，先听我说。",
        "我明天要演讲，有点紧张，但现在给我一个准备方法。",
        "我懂了，谢谢。请原样重复：周五10点开会。",
    ),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--max-tokens", type=int, default=64)
    parser.add_argument("--embedding-cache")
    parser.add_argument(
        "--contrast-probes", action="store_true", help="contrast and short-continuation integration probes"
    )
    args = parser.parse_args()
    model = LargerLocalModel(args.model, args.threads)
    encoder = None
    if args.embedding_cache:
        from agh_cgk.user_relation.semantic import LocalEmbeddingEncoder

        encoder = LocalEmbeddingEncoder(args.embedding_cache)
    sessions = (
        (
            ("我终于考过了，可突然觉得有点空落落的。",),
            ("项目总算完成了，反而觉得心里空空的。",),
            ("终于通过面试了，我很开心，也有点空落落。",),
            ("我终于完成了这个作品，可心里空荡荡的，先听我说。",),
            ("我想报名参加画画比赛。", "我也想试试看，不过有点担心。", "这次直接告诉我怎么开始。"),
        )
        if args.contrast_probes
        else SESSIONS
    )
    turn = 0
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        for session, queries in enumerate(sessions, 1):
            chat = RelationLayer(
                CGKContext(llm=model, budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1)),
                focused_context=True,
                semantic_encoder=encoder,
            )
            chat.load_state(path)
            for query in queries:
                turn += 1
                before = (model.calls, model.total_in, model.total_out)
                out = chat.converse(user_message=query, max_tokens=args.max_tokens, learn_unknown=False)
                row = {
                    "turn": turn,
                    "session": session,
                    "query": query,
                    "reply": out["text"],
                    "model_calls": model.calls - before[0],
                    "input_tokens": model.total_in - before[1],
                    "output_tokens": model.total_out - before[2],
                    "revision": out.get("revision"),
                    "expression": out.get("expression_plan"),
                    "affective_reading": out.get("affective_reading"),
                    "diversity": out.get("expression_diversity"),
                    "warnings": out.get("expression_warnings", []),
                    "semantic": out.get("semantic_repetition"),
                }
                print(json.dumps(row, ensure_ascii=False), flush=True)
            chat.persist_state(path)
        print(
            json.dumps(
                {
                    "turns": turn,
                    "sessions": len(sessions),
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
