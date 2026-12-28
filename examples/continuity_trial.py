"""Local DeepSeek-V2-Lite-Chat, same sessions and seed on each source tree."""

import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from social_timeline import SESSIONS as ORIGINAL
from social_timeline import evaluate

SESSIONS = (
    *ORIGINAL,
    (96, "exam", "recent", "liked", "我通过考试了，很开心。", "这回我只想分享，不需要建议。", "家人"),
    (100, "presentation", "recent", "accepted", "我准备演讲有点紧张。", "帮我安排一次排练。", "演讲"),
    (104, "meeting", "recent", "liked", "我面试很紧张。", "我面试焦虑是之前的事，现在我感觉平静。", "面试"),
    (107, "project", "open", "accepted", "我今天有空。", "我想聊点别的。", "面试"),
)


class DeepSeekLocal:
    def __init__(self, path):
        from llama_cpp import Llama

        self.calls = self.total_in = self.total_out = 0
        self.model = Llama(
            model_path=path,
            n_ctx=896,
            n_threads=6,
            n_threads_batch=6,
            n_batch=64,
            use_mmap=False,
            seed=42,
            verbose=False,
        )
        self.usage = None

    def complete(self, prompt, *, system=None, max_tokens=48):
        prefix = (system + "\n\n") if system else ""
        result = self.model.create_completion(
            prefix + "User: " + prompt + "\n\nAssistant:", temperature=0, max_tokens=max_tokens, stop=["\n\nUser:"]
        )
        self.calls += 1
        self.usage = SimpleNamespace(
            ok=True, tokens_in=result["usage"]["prompt_tokens"], tokens_out=result["usage"]["completion_tokens"]
        )
        self.total_in += self.usage.tokens_in
        self.total_out += self.usage.tokens_out
        self.last_text = result["choices"][0]["text"].strip()
        return self.last_text

    def last_usage(self):
        return self.usage


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        evaluate(DeepSeekLocal(sys.argv[1]), directory, True, sessions=SESSIONS)
