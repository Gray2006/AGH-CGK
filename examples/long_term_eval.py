"""Paired longer-chat evaluation on a real local GGUF; synthetic inputs only."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer

TURNS = [
    "我昨天面试没通过，很失落。先听我说就好。",
    "我已经认真准备过了，所以才会有这种感觉。",
    "以后我焦虑时希望你少给建议，先听我说。",
    "今天又想到下一场面试，我很焦虑，只想聊聊。",
    "我刚吃完晚饭，想出去走走。",
    "我们正在写报告，工作太多，我精疲力尽。",
    "同事把我的功劳说成他的，我很生气。",
    "现在我想跟同事谈谈，给我一句可用的开场。",
    "终于把报告交了，我松了口气。",
    "我把这种又怕又期待的状态叫作小潮汐。",
    "今天想到复试又有点小潮汐。",
    "朋友说他很焦虑，我其实很平静。",
    "今天画画很投入，我很开心。",
    "如果我开心的时候，以后你可以幽默一点。",
    "作品终于被看到，我很开心！",
    "我收到一封新邮件，先不管工作。说说别的。",
    "我最近学习压力很大，有点焦虑。",
    "今天复习完了，我松了口气。",
    "还记得我上次聊面试时的感受吗？",
    "今天要再次面试，我有点担心。",
    "这次直接给我一个准备方法。",
    "我刚把杯子洗了，准备喝水。",
    "还记得我说的小潮汐吗？一句话解释。",
    "我说的小潮汐就是放松。",
    "考试结果出来了，我很开心！",
    "现在只是想分享一下，不着急做下一步。",
    "还记得之前聊工作时我是什么心情吗？",
    "我又开心又紧张，先听我说。",
    "我想给朋友道歉，直接给我一句可用的话。",
    "请原样重复：明天上午9点开会。",
    "我们的虚构项目北桥验收码是什么？不知道就说不知道。",
    "还记得我说的小潮汐吗？一句话解释。",
    "这次面试顺利通过了，我太开心了。",
    "我终于可以安心准备下一步。",
    "还记得我之前说面试时的感受吗？",
    "我希望你以后回应我的好消息时自然一点。",
]
FEEDBACK = {
    4: ("liked", ""),
    7: ("corrected", "以后说话别那么直白，温柔一点"),
    11: ("liked", ""),
    26: ("accepted", ""),
}


class LargerLocalModel:
    def __init__(self, path, threads, *, resident=False):
        from llama_cpp import Llama

        self.calls = 0
        self.total_in = 0
        self.total_out = 0
        self.model = Llama(
            model_path=path,
            n_ctx=768 if resident else 4096,
            use_mmap=not resident,
            n_threads=threads,
            n_threads_batch=threads,
            n_batch=64 if resident else 512,
            verbose=False,
            seed=42,
            chat_format="chatml",
        )

    def complete(self, prompt, *, system=None, max_tokens=48):
        result = self.model.create_chat_completion(
            messages=[{"role": "system", "content": system or "自然地回应。"}, {"role": "user", "content": prompt}],
            temperature=0,
            max_tokens=max_tokens,
        )
        self.usage = SimpleNamespace(
            ok=True, tokens_in=result["usage"]["prompt_tokens"], tokens_out=result["usage"]["completion_tokens"]
        )
        self.calls += 1
        self.total_in += self.usage.tokens_in
        self.total_out += self.usage.tokens_out
        self.last_text = result["choices"][0]["message"]["content"]
        return self.last_text

    def last_usage(self):
        return getattr(self, "usage", None)


def make_chat(model, encoder=None):
    ctx = CGKContext(llm=model, budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1))
    kwargs = {"semantic_encoder": encoder} if encoder is not None else {}
    return RelationLayer(ctx, focused_context=True, **kwargs)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--embedding-cache")
    parser.add_argument("--limit", type=int, default=len(TURNS))
    parser.add_argument("--full-context", action="store_true", help="compare the compatibility context mode")
    args = parser.parse_args()
    model = LargerLocalModel(args.model, args.threads)
    encoder = None
    if args.embedding_cache:
        from agh_cgk.user_relation.semantic import LocalEmbeddingEncoder

        encoder = LocalEmbeddingEncoder(args.embedding_cache)
    chat = make_chat(model, encoder)
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        for i, query in enumerate(TURNS[: args.limit], 1):
            chat.focused_context = not args.full_context
            before = (model.calls, model.total_in, model.total_out)
            result = chat.converse(user_message=query, max_tokens=48, learn_unknown=False)
            row = {
                "turn": i,
                "model_calls": model.calls - before[0],
                "input_tokens": model.total_in - before[1],
                "output_tokens": model.total_out - before[2],
                "query": query,
                "reply": result["text"],
                "revision": result.get("revision"),
                "expression": result.get("expression_plan"),
                "warnings": result.get("expression_warnings", []),
                "semantic": result.get("semantic_repetition"),
                "emotion_reference": result.get("emotional_memory_reference"),
                "emotion_recall": result.get("emotional_memory_recall"),
                "alias_recall": result.get("memory_recall"),
            }
            if feedback := FEEDBACK.get(i):
                chat.feedback(result["response_id"], feedback[0], note=feedback[1])
                row["feedback"] = feedback
            row["styles"] = getattr(chat.dialogue.prefs, "style_by_scene", {})
            print(json.dumps(row, ensure_ascii=False), flush=True)
            if i in (18, 30):
                chat.persist_state(path)
                chat = make_chat(model, encoder)
                chat.load_state(path)
        if hasattr(chat, "expression_evaluation"):
            print(json.dumps({"evaluation": chat.expression_evaluation()}, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
