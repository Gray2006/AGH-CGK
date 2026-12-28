"""Reproduce the two fifth-session prompts under a 192-token ceiling."""

import json
import sys
from tempfile import TemporaryDirectory

from social_timeline import SESSIONS, LargerLocalModel, evaluate


class Probe(LargerLocalModel):
    def complete(self, prompt, *, system=None, max_tokens=48):
        if self.calls == 13:
            self.practice = (prompt, system)
        return super().complete(prompt, system=system, max_tokens=max_tokens)


if __name__ == "__main__":
    model = Probe(sys.argv[1], 6, resident=True)
    with TemporaryDirectory() as directory:
        evaluate(model, directory, True, sessions=SESSIONS)
    prompt, system = model.practice
    with open(sys.argv[2], "w", encoding="utf-8") as f:
        for name, query in [("base", SESSIONS[4][5]), ("candidate", prompt)]:
            model.model.reset()
            answer = model.complete(query, system=system, max_tokens=192)
            print(
                json.dumps(
                    {"arm": name, "prompt": query, "system": system, "reply": answer, "tokens": model.usage.tokens_out},
                    ensure_ascii=False,
                ),
                file=f,
                flush=True,
            )
