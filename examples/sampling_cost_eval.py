"""Same-model comparison of baseline, economy-only and opt-in adaptive sampling."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.generation import DialogueGenerationPolicy
from dynamic_expression_eval import SESSIONS
from long_term_eval import LargerLocalModel


class SamplingLocalModel(LargerLocalModel):
    temperature_supported = True

    def complete(self, prompt, *, system=None, max_tokens=64, temperature=None):
        # Explicit same seed for each call and same model, not claims about
        # model equivalence or production provider randomness.
        result = self.model.create_chat_completion(
            messages=[{"role": "system", "content": system or "自然地回应。"}, {"role": "user", "content": prompt}],
            temperature=0.0 if temperature is None else temperature,
            seed=42,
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


def main(fixtures=SESSIONS, row_diagnostics=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--embedding-cache")
    parser.add_argument("--mode", choices=("control", "economy", "adaptive"), required=True)
    parser.add_argument("--max-tokens", type=int, default=64)
    parser.add_argument("--sessions", type=int, choices=range(1, len(fixtures) + 1), default=len(fixtures))
    args = parser.parse_args()
    model = SamplingLocalModel(args.model, args.threads)
    encoder = None
    if args.embedding_cache:
        from agh_cgk.user_relation.semantic import LocalEmbeddingEncoder

        encoder = LocalEmbeddingEncoder(args.embedding_cache)
    policy = (
        None
        if args.mode == "control"
        else DialogueGenerationPolicy(sampling_enabled=(args.mode == "adaptive"), economy_enabled=True)
    )
    sessions = fixtures[: args.sessions]
    turn = 0
    with TemporaryDirectory() as tmp:
        path = str(Path(tmp) / "profile.json")
        for session, queries in enumerate(sessions, 1):
            chat = RelationLayer(
                CGKContext(llm=model, budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1)),
                focused_context=True,
                semantic_encoder=encoder,
                **({"generation_policy": policy} if policy is not None else {}),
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
                    "generation_control": out.get("generation_control"),
                }
                if row_diagnostics is not None:
                    row["intent_diagnostics"] = row_diagnostics(query, chat, out)
                print(json.dumps(row, ensure_ascii=False), flush=True)
            chat.persist_state(path)
        print(
            json.dumps(
                {
                    "mode": args.mode,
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
