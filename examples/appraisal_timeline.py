"""Compare cause cues on a fixed, synthetic 60-day timeline. No external calls by default."""

import argparse
import json
import os
import urllib.request
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from agh_cgk.adapters.llm_real.client import RealLLM
from agh_cgk.cognition import DAY
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import nuance

# Independent inputs, including cases where a cause must not be asserted.
CASES = (
    (0, "我一直没等到面试结果，有点担心。", "waiting"),
    (2, "我终于收到了面试通知，松了口气。", "uncertainty_resolved"),
    (6, "我原以为能进决赛，结果没入围，好失落。", "expectation_gap"),
    (12, "我不知道为什么，今天特别难过。", "unknown"),
    (18, "我很委屈，这次的付出没人看见。", "effort_unseen"),
    (25, "因为演讲提前了，我有些紧张。", "stated"),
    (35, "我不是因为演讲才紧张。", ""),
    (42, "我朋友一直没收到消息，挺焦虑的。", ""),
    (50, "如果我没等到答复，会不会很焦虑？", ""),
    (60, "我之前迟迟没收到结果很焦虑，但现在已经很开心了。", ""),
)


class PromptProbe:
    """A fixed response exercises the plumbing only. Never score it as a model output."""

    def complete(self, prompt, *, system=None, max_tokens=48):
        return "我在听。"


def openai_probe():
    return RealLLM.from_env(
        {
            "CGK_LLM_BACKEND": "openai",
            "CGK_LLM_MAX_RETRIES": "0",
            "OPENAI_API_KEY": os.environ.get("OPENAI_API_KEY", ""),
        }
    )


def local_probe(model_id, port):
    """Use the local server's chat template, never inherit cloud credentials."""
    if not 1 <= port <= 65535 or not model_id.strip():
        raise ValueError("Expected a model ID and a valid local port")
    base = f"http://127.0.0.1:{port}/v1"
    with urllib.request.urlopen(base + "/models", timeout=10) as response:
        models = json.load(response)["data"]
    if not any(entry.get("id") == model_id for entry in models):
        raise ValueError(f"Local server does not list {model_id}")
    return RealLLM.from_env(
        {
            "CGK_LLM_BACKEND": "ollama",
            "CGK_LLM_BASE_URL": base,
            "CGK_LLM_MODEL": model_id,
            "CGK_LLM_MAX_RETRIES": "0",
        }
    )


class DraftReplay:
    """One stored draft per case. Do not silently fabricate a second revision."""

    def __init__(self):
        path = Path(__file__).resolve().parents[1] / "docs/evaluation/appraisal-session-drafts.json"
        self.current = None
        self.drafts = json.loads(path.read_text(encoding="utf-8"))["drafts"]

    def complete(self, prompt, *, system=None, max_tokens=48):
        if self.current is None:
            raise RuntimeError("replay has no second draft")
        draft, self.current = self.current, None
        return draft


def run(model, directory, baseline):
    profile = Path(directory) / "state.json"
    rows = []
    # Run both variants in isolated processes for a real GGUF experiment.
    with patch.object(nuance, "_cause_cue", return_value="") if baseline else nullcontext():
        for day, query, expected in CASES:
            ctx = CGKContext(
                clock=FakeClock((20000 + day) * DAY),
                llm=model,
                budget=BudgetVector(compute_units=100000, wall_ms=60000, usd=1),
            )
            chat = RelationLayer(ctx, longitudinal_feedback=True)
            if rows and not chat.load_state(str(profile))["loaded"]:
                raise RuntimeError("missing profile after restart")
            if isinstance(model, DraftReplay):
                model.current = model.drafts[query]
            out = chat.converse(
                user_message=query,
                learn_unknown=False,
                max_tokens=64,
                retry_repetition=not isinstance(model, DraftReplay),
            )
            if isinstance(model, RealLLM) and (model.total_tokens()["failed"] or not out.get("text")):
                raise RuntimeError("incomplete model timeline")

            observed = out["affective_reading"]["cause_cue"]
            rows.append(
                {
                    "day": day,
                    "query": query,
                    "expected": expected,
                    "observed": observed,
                    "prompt_hash": out["system_prompt_hash"],
                    "reply": None if isinstance(model, PromptProbe) else out["text"],
                    "revision": out["revision"],
                    "warnings": out.get("expression_warnings", []),
                }
            )
            chat.persist_state(str(profile))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--local-model", help="Exact model ID on a local OpenAI-compatible server")
    parser.add_argument("--port", type=int, help="Local inference port (default 8000)")
    modes.add_argument("--openai", action="store_true", help="Send synthetic cases to the paid OpenAI API")
    modes.add_argument("--replay", action="store_true", help="Replay static GPT session examples offline")
    modes.add_argument("--gguf", type=Path, help="Run local ChatML inference instead of the prompt-only probe")
    parser.add_argument("--baseline", action="store_true", help="Suppress only the cause classifier")
    args = parser.parse_args()
    model = PromptProbe()
    mode = "prompts_only"
    if args.port is not None and args.local_model is None:
        parser.error("--port requires --local-model")
    if args.local_model is not None:
        try:
            model = local_probe(args.local_model, 8000 if args.port is None else args.port)
        except (OSError, ValueError, KeyError) as exc:
            parser.error(f"Local model unavailable: {exc}")
        mode = model.config.model
    elif args.openai:
        model = openai_probe()
        mode = model.config.model
    elif args.replay:
        model = DraftReplay()
        mode = "offline_session_drafts"
    elif args.gguf:
        mode = "gguf"
        from long_term_eval import LargerLocalModel

        model = LargerLocalModel(str(args.gguf), 4)
    with TemporaryDirectory() as directory:
        rows = run(model, directory, args.baseline)
    usage = model.total_tokens() if isinstance(model, RealLLM) else {}
    print(
        json.dumps(
            {
                "mode": mode,
                "baseline": args.baseline,
                "calls": usage.get("calls", getattr(model, "calls", 0)),
                "input_tokens": usage.get("in", getattr(model, "total_in", 0)),
                "output_tokens": usage.get("out", getattr(model, "total_out", 0)),
                "rows": rows,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
