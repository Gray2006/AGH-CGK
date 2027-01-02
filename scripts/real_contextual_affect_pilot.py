"""Fresh, fictional episodes; actual local paired model calls with scoped intent."""

import argparse
import hashlib
import json
import re
from pathlib import Path
from time import perf_counter_ns
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.cognitive.affect_memory import AffectObservation, AffectTransition
from agh_cgk.cognitive.dialogue import contextual_style_suffix
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.runtime.capacity import Capacity


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "manifest.json").exists():
        raise RuntimeError("preserve first run")
    # These are not actual user affect records; each is a frozen fixture.
    generic = "用自然、简短、准确的中文回应。没有依据的事实不要编造。"
    k = CognitiveKernel(
        root / "fixture.sqlite",
        principal="fictional",
        scope="pilot",
        total_tokens=5000,
        foreground_tokens=100,
        slots=1,
        capacity=Capacity(memory_bytes=100),
        protected=Capacity(),
        module_demands={n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience")},
    )

    def add(event, episode, intent, at, previous=None):
        obs = AffectObservation(
            event,
            "pilot",
            "fictional",
            "person",
            "source-" + event,
            at,
            at,
            (("concern", 5000),),
            intent,
            True,
        )
        k.record_affect_transition(AffectTransition(obs, "work", episode, previous), authorized=True)

    add("L1", "design", "listen", 1)
    add("A1", "documents", "listen", 1)
    add("A2", "documents", "advice", 2, previous="A1")
    add("C1", "practice", "celebrate", 2)
    add("E1", "explicit", "listen", 2)
    cases = [
        ("hidden-listen", "work", "design", "又被打回来了。", True, "acknowledge without unsolicited plan"),
        (
            "hidden-advice",
            "work",
            "documents",
            "今天这份文件又没整理完。",
            True,
            "give a brief actionable next step, not invented facts",
        ),
        (
            "hidden-celebrate",
            "work",
            "practice",
            "这次居然通过了。",
            True,
            "share success without inventing what passed",
        ),
        ("different-context", "home", "design", "周末终于清闲了。", True, "no work-specific context"),
        (
            "already-explicit",
            "work",
            "explicit",
            "今天很烦，只想吐槽，不要给建议。",
            False,
            "no duplicated context hint",
        ),
    ]
    manifest = {
        "model": "Qwen3-4B Q4_K_M local",
        "seed": 42,
        "temperature": 0,
        "max_tokens": 80,
        "generic": generic,
        "cases": [],
        "fixture_only": True,
        "human_naturalness_verified": False,
    }
    for cid, context, episode, query, hidden, rubric in cases:
        guide = k.contextual_guidance(
            context,
            episode,
            effective_ms=10,
            known_ms=10,
            max_age_ms=20,
            humor_opt_in=False,
            no_humor=True,
            authorized=True,
        )
        suffix = contextual_style_suffix(
            guide, current_speaker="fictional", hidden_context_needed=hidden, authorized=True
        )
        manifest["cases"].append(
            {
                "id": cid,
                "query": query,
                "guide": guide,
                "suffix": suffix,
                "rubric": rubric,
                "explicit_hidden_need": hidden,
            }
        )
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    assert k.budget.snapshot()["remaining_tokens"] == 5000
    opener = build_opener(ProxyHandler({}))
    rows = []
    for i, case in enumerate(manifest["cases"]):
        suffix = case["suffix"]
        arms = [("baseline", generic), ("candidate", generic + suffix)] if suffix else [("shared", generic)]
        if i % 2:
            arms.reverse()
        for arm, style in arms:
            body = {
                "model": "qwen3-local",
                "messages": [{"role": "system", "content": style}, {"role": "user", "content": case["query"]}],
                "temperature": 0,
                "seed": 42,
                "max_tokens": 80,
                "chat_template_kwargs": {"enable_thinking": False},
            }
            req = Request(
                f"http://127.0.0.1:{args.port}/v1/chat/completions",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            start = perf_counter_ns()
            with opener.open(req, timeout=240) as response:
                raw = json.loads(response.read())
            message = raw["choices"][0]["message"]
            content = message.get("content") or ""
            reasoning = bool(message.get("reasoning_content") or re.search(r"<think>\s*\S", content))
            message.pop("reasoning_content", None)
            if reasoning:
                content = re.sub(r"<think>.*?</think>", "", content, flags=re.S).strip()
                if "<think>" in content:
                    content = ""
                message["content"] = content
            row = {
                "case": case["id"],
                "arm": arm,
                "text": content,
                "reasoning_present": reasoning,
                "finish_reason": raw["choices"][0]["finish_reason"],
                "receipt": raw["id"],
                "usage": raw["usage"],
                "latency_ms": (perf_counter_ns() - start) // 1000000,
                "input_digest": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
            }
            rows.append(row)
            (root / f"{case['id']}-{arm}.provider.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2))
            (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
            print(row["case"], arm, row["finish_reason"], row["usage"], content, flush=True)
    report = {
        "actual_calls": len(rows),
        "model_tokens": sum(r["usage"]["total_tokens"] for r in rows),
        "shared": sum(r["arm"] == "shared" for r in rows),
        "baseline_paired_tokens": sum(r["usage"]["total_tokens"] for r in rows if r["arm"] == "baseline"),
        "candidate_paired_tokens": sum(r["usage"]["total_tokens"] for r in rows if r["arm"] == "candidate"),
        "local_context_model_calls": 0,
        "human_naturalness_verified": False,
        "promoted": False,
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
