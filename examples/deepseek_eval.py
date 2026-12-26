"""Local DeepSeek-R1 distill comparison. Only final answers, never reasoning traces, are recorded."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from long_term_eval import FEEDBACK, TURNS, make_chat


class DeepSeekLocalModel:
    def __init__(self, path, threads, *, direct=False):
        from llama_cpp import Llama

        self.model = Llama(
            model_path=path, n_ctx=4096, n_threads=threads, n_threads_batch=threads, verbose=False, seed=42, n_batch=512
        )
        self.calls = self.total_in = self.total_out = self.incomplete = self.reasoning_tokens = 0
        self.usage = None
        self.last_text = ""
        self.direct = direct

    def complete(self, prompt, *, system=None, max_tokens=192):
        # DeepSeek-R1 usage recommendation: all guidance in the user message, not a system role.
        text = f"回复守则：{system or '自然回答。'}\n\n当前对话：{prompt}\n\n请简短思考，最后只输出自然中文回复。"
        prefix = "<think>\n</think>\n" if self.direct else "<think>\n"
        tokens = self.model.tokenize((f"<｜User｜>{text}<｜Assistant｜>" + prefix).encode(), add_bos=True, special=True)
        result = self.model.create_completion(
            prompt=tokens,
            max_tokens=max_tokens,
            temperature=0.6,
            top_p=0.95,
            seed=42,
            stop=["<｜end▁of▁sentence｜>", "<｜User｜>"],
        )
        usage = result["usage"]
        raw = result["choices"][0]["text"]
        self.calls += 1
        self.total_in += usage["prompt_tokens"]
        self.total_out += usage["completion_tokens"]
        self.usage = SimpleNamespace(ok=True, tokens_in=usage["prompt_tokens"], tokens_out=usage["completion_tokens"])
        self.last_text = ""
        # Prefix explicitly starts thinking: if a final-answer delimiter is missing, fail closed.
        if "</think>" not in raw:
            if not self.direct or "<think>" in raw:
                self.incomplete += 1
                self.reasoning_tokens += usage["completion_tokens"]
                return ""
            answer = raw
        else:
            reasoning, answer = raw.split("</think>", 1)
            self.reasoning_tokens += len(self.model.tokenize(reasoning.encode(), add_bos=False))
        if "<think>" in answer or result["choices"][0]["finish_reason"] == "length":
            self.incomplete += 1
            return ""
        self.last_text = answer.strip()
        return self.last_text

    def last_usage(self):
        return self.usage


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--embedding-cache")
    parser.add_argument("--max-tokens", type=int, default=192)
    parser.add_argument("--limit", type=int, default=len(TURNS))
    parser.add_argument(
        "--direct-answer",
        action="store_true",
        help="diagnostic bypass of reasoning prefix; not recommended DeepSeek R1 settings",
    )
    args = parser.parse_args()
    model = DeepSeekLocalModel(args.model, args.threads, direct=args.direct_answer)
    encoder = None
    if args.embedding_cache:
        from agh_cgk.user_relation.semantic import LocalEmbeddingEncoder

        encoder = LocalEmbeddingEncoder(args.embedding_cache)
    chat = make_chat(model, encoder)
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        for i, query in enumerate(TURNS[: args.limit], 1):
            prev = (model.calls, model.total_in, model.total_out, model.incomplete, model.reasoning_tokens)
            result = chat.converse(user_message=query, max_tokens=args.max_tokens, learn_unknown=False)
            row = {
                "turn": i,
                "query": query,
                "reply": result["text"],
                "revision": result.get("revision"),
                "calls": model.calls - prev[0],
                "input_tokens": model.total_in - prev[1],
                "output_tokens": model.total_out - prev[2],
                "incomplete_generations": model.incomplete - prev[3],
                "estimated_reasoning_tokens": model.reasoning_tokens - prev[4],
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
            print(json.dumps(row, ensure_ascii=False), flush=True)
            if i in (18, 30):
                chat.persist_state(path)
                chat = make_chat(model, encoder)
                chat.load_state(path)
        print(
            json.dumps(
                {
                    "evaluation": chat.expression_evaluation(),
                    "model_calls": model.calls,
                    "input_tokens": model.total_in,
                    "output_tokens": model.total_out,
                    "incomplete_generations": model.incomplete,
                    "estimated_reasoning_tokens": model.reasoning_tokens,
                },
                ensure_ascii=False,
            ),
            flush=True,
        )


if __name__ == "__main__":
    main()
