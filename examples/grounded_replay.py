"""Independent eight-session synthetic replay. Run each arm in a fresh process."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from agh_cgk.user_relation.notebook import LocalNotebook
from episode_trial import BudgetVector, CGKContext, FakeClock, RelationLayer

# Fixed before generation. Follow-ups require earlier sessions or abstention.
SESSIONS = (
    ("我最近在学修复旧海报，第一次接到委托，有点紧张。", None),
    ("我每周六都去河边画速写，今天终于敢给人看了，又开心又忐忑。", None),
    ("我喜欢用竹子做风筝，这次怎么都飞不起来，好沮丧。", "你还记得我在学修复什么吗？"),
    ("借来的小提琴还没送到，我有点慌。先听我说就好。", "还记得我每周六去哪里画速写吗？"),
    ("我最近在练水下摄影，拍到第一张清晰的照片了，太开心了！", None),
    ("轮到我给天文馆的观众讲星座了，有点紧张。", "你记得我喜欢用什么做风筝吗？"),
    ("第一次自己去划皮艇，既期待又担心。", "还记得我最近在练哪种摄影吗？"),
    ("乐队选拔结束了，我以为会很兴奋，结果心里空落落的。", "你还记得我养的猫叫什么吗？"),
)


class Local35:
    def __init__(self, path):
        from llama_cpp import Llama

        self.model = Llama(
            model_path=path,
            n_ctx=1024,
            n_threads=6,
            n_threads_batch=6,
            n_batch=128,
            use_mmap=True,
            seed=42,
            verbose=False,
        )
        self.calls = 0
        self.usage = None

    def complete(self, prompt, *, system=None, max_tokens=64):
        template = (
            f"<|im_start|>system\n{system or ''}<|im_end|>\n<|im_start|>user\n{prompt}<|im_end|>\n"
            "<|im_start|>assistant\n<think>\n\n</think>\n\n"
        )
        result = self.model.create_completion(
            template, temperature=0, max_tokens=max_tokens, stop=["<|im_end|>", "<|im_start|>"]
        )
        self.calls += 1
        self.usage = SimpleNamespace(
            ok=True, tokens_in=result["usage"]["prompt_tokens"], tokens_out=result["usage"]["completion_tokens"]
        )
        return result["choices"][0]["text"].strip()

    def last_usage(self):
        return self.usage


def calls(model):
    if hasattr(model, "total_tokens"):
        usage = model.total_tokens()
        if usage["failed"]:
            raise RuntimeError("incomplete local inference")
        return usage["calls"]
    return model.calls


def run(model, root, candidate):
    for i, turns in enumerate(SESSIONS):
        day = 10 * i
        ctx = CGKContext(
            clock=FakeClock((20000 + day) * 86400000),
            llm=model,
            budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1),
        )
        opts = {}
        if candidate:
            opts.update(grounded_dialogue=True, notebook=LocalNotebook(root / "local.db", automatic=True))
        chat = RelationLayer(ctx, focused_context=True, longitudinal_feedback=True, **opts)
        if i:
            chat.load_state(root / "profile.json")
        for j, query in enumerate(turns):
            if query is None:
                continue
            before = calls(model)
            out = chat.converse(user_message=query, max_tokens=64, learn_unknown=False)
            row = {
                "day": day,
                "candidate": candidate,
                "recall": bool(j),
                "query": query,
                "reply": out["text"],
                "revision": out["revision"],
                "calls": calls(model) - before,
                "tokens": out["llm_tokens"],
                "note": out.get("note_status"),
                "review": out.get("dialogue_review"),
            }
            print(json.dumps(row, ensure_ascii=False), flush=True)
        chat.persist_state(root / "profile.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("gguf", nargs="?")
    source.add_argument("--local-model", help="exact model ID on a local compatible server")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    if args.local_model is not None:
        from appraisal_timeline import local_probe

        model = local_probe(args.local_model, args.port)
    else:
        model = Local35(args.gguf)
    with TemporaryDirectory() as d:
        run(model, Path(d), args.candidate)
