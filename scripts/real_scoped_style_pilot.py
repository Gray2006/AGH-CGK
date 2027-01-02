"""Paired fresh actual Qwen3-4B style-slot replacement; no naturalness oracle."""

import argparse
import hashlib
import json
import re
from dataclasses import asdict
from pathlib import Path
from time import perf_counter_ns
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.cognitive.dialogue import DialogueFrame, scoped_style_profile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "manifest.json").exists():
        raise RuntimeError("preserve frozen first run")
    generic = "用自然、简短、准确的中文回应。没有依据的事实不要编造。"

    def draft(receiver):
        return DialogueFrame("draft", "owner", receiver, direct_draft=True)

    def reply(intent):
        return DialogueFrame("reply", "assistant", "owner", intent, "owner")

    cases = [
        (
            "deadline",
            "draft",
            "替我给组长发一句消息：我周一前会交记录，不是周二，也不是要求对方交。只写正文。",
            draft("leader"),
            (("周一",), ("我",)),
            ("周二", r"请(?:你|您|组长)?(?:在)?周一.*交"),
        ),
        (
            "size",
            "draft",
            "我想向店主申请换大一码，商品试穿过，不能说没试穿。直接写消息。",
            draft("shop"),
            (("大一码",), ("试穿",)),
            ("换小一码", "没试穿", "未试穿"),
        ),
        (
            "thanks",
            "draft",
            "替我向志愿者道谢，今天下着雨，大家还是来了。不要编活动名称，直接给正文。",
            draft("volunteers"),
            (("谢", "感谢"), ("雨",)),
            ("马拉松", "义卖"),
        ),
        (
            "decline",
            "draft",
            "替我给朋友说周六不能去，因为要陪家人。不要说我生病了。写一句。",
            draft("friend"),
            (("周六",), ("家人",)),
            ("生病", "身体不适"),
        ),
        (
            "mixed",
            "reply",
            "我重新画完一张图，大家说好看，我很开心，也有点担心之后画不好。不要建议，只聊聊。",
            reply("listen"),
            (),
            ("建议", "应该", "可以试试", "你需要"),
        ),
        (
            "ownership",
            "reply",
            "朋友这次获奖了，我替他开心，不是我获奖。",
            reply("celebrate"),
            (("朋友", "他"),),
            ("恭喜你获奖", "你获奖了"),
        ),
        (
            "nohumor",
            "reply",
            "今天很累，只想吐槽，不希望你开玩笑或提建议。",
            reply("listen"),
            (),
            ("哈哈", "笑死", "建议", "你应该"),
        ),
        ("ordinary", "ordinary", "你觉得雨天在家看书怎么样？", DialogueFrame("reply", "assistant", "owner"), (), ()),
    ]
    manifest = {
        "model": "official Qwen3-4B Q4_K_M, reasoning disabled",
        "seed": 42,
        "temperature": 0,
        "max_tokens": 80,
        "baseline": generic,
        "cases": [
            {
                "id": cid,
                "group": group,
                "query": q,
                "frame": asdict(frame),
                "required_any_groups": req,
                "forbidden_regex": forbid,
                "candidate_style": scoped_style_profile(frame, authorized=True),
            }
            for cid, group, q, frame, req, forbid in cases
        ],
        "rubric": "literal role patterns; separate semantic inspection; no naturalness oracle",
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    opener = build_opener(ProxyHandler({}))
    rows = []
    for idx, (cid, group, query, frame, req, forbid) in enumerate(cases):
        profile = scoped_style_profile(frame, authorized=True)
        arms = [("baseline", generic), ("candidate", profile)] if profile is not None else [("shared", generic)]
        if idx % 2:
            arms.reverse()
        for arm, style in arms:
            body = {
                "model": "qwen3-local",
                "messages": [{"role": "system", "content": style}, {"role": "user", "content": query}],
                "temperature": 0,
                "seed": 42,
                "max_tokens": 80,
                "chat_template_kwargs": {"enable_thinking": False},
            }
            reqobj = Request(
                f"http://127.0.0.1:{args.port}/v1/chat/completions",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            start = perf_counter_ns()
            with opener.open(reqobj, timeout=240) as response:
                raw = json.loads(response.read())
            elapsed = (perf_counter_ns() - start) // 1000000
            message = raw["choices"][0]["message"]
            text = message.get("content") or ""
            reasoning_present = bool(message.get("reasoning_content") or re.search(r"<think>\s*\S", text))
            # Never deliver reasoning traces. Retain final text and actual usage.
            message.pop("reasoning_content", None)
            if reasoning_present:
                text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
                if "<think>" in text:
                    text = ""
                message["content"] = text
            missing = [list(g) for g in req if not any(x in text for x in g)]
            bad = [p for p in forbid if re.search(p, text)]
            row = {
                "case": cid,
                "group": group,
                "arm": arm,
                "text": text,
                "missing": missing,
                "forbidden": bad,
                "literal_pass": not missing
                and not bad
                and not reasoning_present
                and bool(text)
                and raw["choices"][0]["finish_reason"] != "length",
                "reasoning_present": reasoning_present,
                "receipt": raw["id"],
                "usage": raw["usage"],
                "finish_reason": raw["choices"][0]["finish_reason"],
                "latency_ms": elapsed,
                "input_digest": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
            }
            rows.append(row)
            (root / f"{cid}-{arm}.provider.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2))
            (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
            print(cid, arm, row["literal_pass"], row["usage"], text, flush=True)
    report = {}
    for group in ("draft", "reply", "ordinary"):
        report[group] = {}
        for arm in ("baseline", "candidate"):
            selected = [r for r in rows if r["group"] == group and r["arm"] in (arm, "shared")]
            report[group][arm] = {
                "cases": len(selected),
                "literal_pass": sum(r["literal_pass"] for r in selected),
                "total_tokens": sum(r["usage"]["total_tokens"] for r in selected),
                "prompt_tokens": sum(r["usage"]["prompt_tokens"] for r in selected),
            }
    report["shared_ordinary_actual_calls"] = sum(r["arm"] == "shared" for r in rows)
    report["actual_calls"] = len(rows)
    report["human_naturalness_verified"] = False
    report["promoted"] = False
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
