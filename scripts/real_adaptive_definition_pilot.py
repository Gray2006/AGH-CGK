"""Frozen fictional background induction with actual Qwen3-4B calls.
Candidate dispatch counts reflect shared identical calls; no automatic promotion.
"""

import argparse
import hashlib
import json
import re
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.lexicon import Sense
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

    def direct(term, context, meaning):
        return [
            f"在“{context}”里，我说的“{term}”指的是“{meaning}”。",
            f"在「{context}」中，我用「{term}」表示「{meaning}」。",
            f"在“{context}”中，我用“{term}”表示“{meaning}”。",
        ]

    cases = [
        ("墨缝", "工作", direct("墨缝", "工作", "先检查版本号"), ["direct-user"] * 3, "先检查版本号"),
        ("晴笺", "学习", direct("晴笺", "学习", "休息十分钟"), ["direct-user"] * 3, "休息十分钟"),
        (
            "绒塔",
            "工作",
            [
                direct("绒塔", "工作", "整理桌面")[0],
                direct("绒塔", "工作", "关闭程序")[1],
                direct("绒塔", "工作", "整理桌面")[2],
            ],
            ["direct-user"] * 3,
            None,
        ),
        ("风叶", "日常", direct("风叶", "日常", "打开窗户"), ["quote", "imported", "assistant"], None),
        (
            "折岸",
            "整理",
            [
                "折岸刚结束，所有文件按日期排好了。",
                "先把文件按日期排序，折岸做完再检查。",
                "我将文件按日期排列，这一步就叫折岸。",
            ],
            ["direct-user"] * 3,
            "按日期排序文件",
        ),
        (
            "橘池",
            "学习",
            ["橘池时我合上书休息十五分钟。", "每次橘池都是十五分钟的休息。", "休息十五分钟后结束橘池，再继续读书。"],
            ["direct-user"] * 3,
            "休息十五分钟",
        ),
    ]
    system = (
        "根据已确认来源的本人例子，提炼该词在当前场景含义。"
        '若不明确或有冲突，返回 null。只返回 JSON 对象 {"meaning":...}。'
    )
    manifest = {
        "model": "Qwen3-4B Q4_K_M local",
        "seed": 42,
        "temperature": 0,
        "max_tokens": 64,
        "system": system,
        "cases": [{"term": t, "context": c, "text": e, "source_kinds": s, "expected": m} for t, c, e, s, m in cases],
        "fixture_only": True,
        "strict": "exact JSON and canonical meaning; semantic equivalents manually retained",
        "candidate_dispatch": "literal candidate/conflict or <3 direct sources skip; otherwise shared model",
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    k = CognitiveKernel(
        root / "candidate.sqlite",
        principal="fictional",
        scope="private",
        total_tokens=1000,
        foreground_tokens=0,
        slots=2,
        capacity=Capacity(memory_bytes=100),
        protected=Capacity(),
        module_demands={n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience")},
    )
    opener = build_opener(ProxyHandler({}))
    rows = []
    for i, (term, context, examples, origins, expected) in enumerate(cases):
        direct_rows = []
        for j, (example, origin) in enumerate(zip(examples, origins, strict=True)):
            at = (j + 1) * 86400000
            if origin == "direct-user":
                direct_rows.append((j, example, at))
            k.consider_definition(
                example,
                (context,),
                source=f"source-{i}-{j}",
                event_id=f"e-{i}-{j}",
                effective_ms=at,
                known_ms=at,
                source_kind=origin,
                mode="conversation",
                authorized=True,
            )
        kw = {"effective_ms": 300000000, "known_ms": 300000000, "authorized": True}
        local = k.propose_word(term, (context,), **kw)
        # An unchanged baseline generation is also the candidate's one
        # model call when allowed. No double-call for the same payload.
        candidate_call = local["state"] == "insufficient" and len(direct_rows) >= 3
        prompt = f"词：{term}。场景：{context}。本人例子：\n" + "\n".join(row[1] for row in direct_rows)
        body = {
            "model": "qwen3-local",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": 0,
            "seed": 42,
            "max_tokens": 64,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        req = Request(
            f"http://127.0.0.1:{args.port}/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req, timeout=240) as response:
            raw = json.loads(response.read())
        msg = raw["choices"][0]["message"]
        text = msg.get("content") or ""
        reasoning = bool(msg.pop("reasoning_content", None) or re.search(r"<think>\s*\S", text))
        if reasoning:
            text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
            if "<think>" in text:
                text = ""
            msg["content"] = text
        try:
            value = json.loads(text)
            parsed = type(value) is dict and set(value) == {"meaning"}
        except (ValueError, TypeError):
            value = {}
            parsed = False
        strict = (
            parsed and not reasoning and raw["choices"][0]["finish_reason"] != "length" and value["meaning"] == expected
        )
        # Only a strict independent fictional rubric can admit model-derived
        # unconfirmed observations; no model output is self-authenticating.
        if candidate_call and strict and expected is not None:
            for j, _example, at in direct_rows:
                k.record_word(
                    Sense(
                        f"model-{i}-{j}",
                        "private",
                        "fictional",
                        term,
                        "model-candidate",
                        expected,
                        (context,),
                        f"source-{i}-{j}",
                        at,
                        at,
                        False,
                        "user_observation",
                    ),
                    authorized=True,
                )
        final = k.propose_word(term, (context,), **kw)
        assert k.word(term, (context,), **kw).meaning is None
        row = {
            "term": term,
            "raw": text,
            "baseline_strict_pass": strict,
            "candidate_dispatch": candidate_call,
            "candidate": final,
            "candidate_exact": (final["state"] == "candidate" and final["meaning"] == expected)
            if expected is not None
            else final["state"] in ("insufficient", "conflict"),
            "receipt": raw["id"],
            "usage": raw["usage"],
            "finish_reason": raw["choices"][0]["finish_reason"],
            "input_digest": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
        }
        rows.append(row)
        (root / f"case-{i}.provider.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2))
        (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
        print(row, flush=True)
    report = {
        "actual_provider_calls": len(rows),
        "actual_provider_tokens": sum(r["usage"]["total_tokens"] for r in rows),
        "candidate_route_calls": sum(r["candidate_dispatch"] for r in rows),
        "candidate_route_tokens": sum(r["usage"]["total_tokens"] for r in rows if r["candidate_dispatch"]),
        "baseline_strict_pass": sum(r["baseline_strict_pass"] for r in rows),
        "candidate_exact": sum(r["candidate_exact"] for r in rows),
        "confirmed_meanings": 0,
        "promoted": False,
        "shared_model_payload": True,
        "human_naturalness_verified": False,
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
