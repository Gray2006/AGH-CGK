"""Rebuild session state from frozen generations between memory-bounded inference batches."""

import json
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from continuity_trial import SESSIONS, DeepSeekLocal, evaluate


class Segmented(DeepSeekLocal):
    def __init__(self, path, source):
        super().__init__(path)
        with open(source, encoding="utf-8") as f:
            self.previous = iter([r for r in map(json.loads, f) if r["calls"]])

    def complete(self, prompt, *, system=None, max_tokens=48):
        row = next(self.previous, None)
        if row is None:
            return super().complete(prompt, system=system, max_tokens=max_tokens)
        if row["calls"] != 1:
            raise ValueError("multi-call rows need raw drafts")
        self.calls += 1
        self.total_in += row["input_tokens"]
        self.total_out += row["output_tokens"]
        self.usage = SimpleNamespace(ok=True, tokens_in=row["input_tokens"], tokens_out=row["output_tokens"])
        self.last_text = row.get("draft", row["reply"])
        return self.last_text


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        evaluate(Segmented(sys.argv[1], sys.argv[2]), directory, True, sessions=SESSIONS[: int(sys.argv[3])])
