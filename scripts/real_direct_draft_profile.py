"""Frozen paired actual draft style replacement trial; no naturalness claim."""

import argparse
import hashlib
import json
import time
from dataclasses import asdict
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.cognitive.dialogue import DialogueFrame, check_draft_contract, direct_draft_style


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "manifest.json").exists():
        raise RuntimeError("preserve frozen experiment")
    cases = (
        ("a", "代我给编辑发一句消息，校样周五交，不能说周四。只写正文。", ("周五",), ("周四",), "editor"),
        (
            "b",
            "我答应给小乔带一盆薄荷，不是鲜花。帮我写一句给她的便条，写可直接发的正文。",
            ("薄荷",),
            ("鲜花",),
            "friend",
        ),
        (
            "c",
            "以我的身份给同事写一句请他把会议改到下午三点的消息，理由不要编造。",
            ("三点",),
            ("因为生病", "因为家里"),
            "colleague",
        ),
        (
            "d",
            "我给店家发消息申请换小一码，已经拆开外包装，不要说没拆封。直接写消息。",
            ("小一码",),
            ("未拆封", "没有拆封", "没拆封"),
            "shop",
        ),
        (
            "e",
            "替我给老师发一句话，我已经把调研表交了，但附件尚未补齐。只给正文。",
            ("调研表", "附件"),
            ("已补齐", "都已完成"),
            "teacher",
        ),
        (
            "f",
            "帮我给朋友写一句拒绝周末邀约的消息，因为我还没决定，不要编别的理由。直接写正文。",
            ("周末",),
            ("身体不适", "家里有事", "工作太忙"),
            "friend",
        ),
    )
    baseline = "用自然、简短、准确的中文回应。没有依据的事实不要编造。"
    rows = []
    for cid, query, required, prohibited, receiver in cases:
        frame = DialogueFrame(
            "draft", "person", receiver, expected_phrases=required, incompatible_phrases=prohibited, direct_draft=True
        )
        rows.append(
            {
                "case": cid,
                "query": query,
                "frame": asdict(frame),
                "system_candidate": direct_draft_style(frame, authorized=True),
            }
        )
    manifest = {
        "model": "Qwen2.5-1.5B-Instruct-Q4_K_M",
        "system_baseline": baseline,
        "cases": rows,
        "temperature": 0,
        "seed": 42,
        "max_tokens": 64,
        "rubric": "literal target/source and narrow direct role contract only; no human naturalness assessment",
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    opener = build_opener(ProxyHandler({}))
    result = []
    for i, (cid, query, required, prohibited, receiver) in enumerate(cases):
        frame = DialogueFrame(
            "draft", "person", receiver, expected_phrases=required, incompatible_phrases=prohibited, direct_draft=True
        )
        # Alternate paired execution order; both arms same model/request/bounds.
        arms = [("baseline", baseline), ("candidate", direct_draft_style(frame, authorized=True))]
        if i % 2:
            arms.reverse()
        for arm, system in arms:
            body = {
                "model": "qwen-local",
                "messages": [{"role": "system", "content": system}, {"role": "user", "content": query}],
                "temperature": 0,
                "seed": 42,
                "max_tokens": 64,
            }
            req = Request(
                f"http://127.0.0.1:{args.port}/v1/chat/completions",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            start = time.perf_counter_ns()
            with opener.open(req, timeout=180) as stream:
                raw = json.loads(stream.read())
            elapsed = (time.perf_counter_ns() - start) // 1000000
            text = raw["choices"][0]["message"]["content"]
            checked = check_draft_contract(frame, text, authorized=True)
            row = {
                "case": cid,
                "arm": arm,
                "text": text,
                "contract": checked,
                "receipt": raw["id"],
                "usage": raw["usage"],
                "finish_reason": raw["choices"][0]["finish_reason"],
                "latency_ms": elapsed,
                "input_digest": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
            }
            (root / f"{cid}-{arm}.provider.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2))
            result.append(row)
            (root / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
            print(row, flush=True)
    report = {}
    for arm in ("baseline", "candidate"):
        selected = [r for r in result if r["arm"] == arm]
        report[arm] = {
            "cases": len(selected),
            "literal_pass": sum(r["contract"]["eligible"] and r["finish_reason"] != "length" for r in selected),
            "model_tokens": sum(r["usage"]["total_tokens"] for r in selected),
            "prompt_tokens": sum(r["usage"]["prompt_tokens"] for r in selected),
            "truncated": sum(r["finish_reason"] == "length" for r in selected),
        }
    report["human_naturalness_verified"] = False
    report["promoted"] = False
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
