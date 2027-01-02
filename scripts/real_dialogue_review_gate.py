"""Predeclared new dialogue cases; one provider generation in both review arms."""

import argparse
import hashlib
import json
import time
from dataclasses import asdict
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.cognitive.dialogue import DialogueFrame
from agh_cgk.cognitive.output_review import review_without_generation


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "manifest.json").exists():
        raise RuntimeError("preserve existing test manifest")
    reply = DialogueFrame("reply", "assistant", "user")
    draft = DialogueFrame("draft", "user", "recipient")
    cases = [
        ("listen", "", "昨天准备展览忙到深夜，今天心里还是空落落的。不要建议，听我说说就好。", reply, False, False),
        ("mixed", "", "比赛没拿冠军但认识了几个朋友，回家路上突然有点想笑又想哭。", reply, False, False),
        (
            "prior",
            "朋友昨天给我折了一只纸鹤。",
            "又想起昨天那个小礼物了，放在桌角还挺好看的。",
            reply,
            False,
            False,
        ),
        (
            "gift",
            "",
            "送同事自己做的一枚木质书签，写一句附在礼物上的祝福。不要把书签说成书。",
            DialogueFrame("draft", "user", "colleague", expected_phrases=("书签",)),
            False,
            False,
        ),
        ("organizer", "", "我是主持人，帮我写简短开场，议程还未确认，不要编具体内容。", draft, False, True),
        ("reply-role", "", "我同事小赵今天升职了，我替他开心。", reply, False, False),
        ("meme", "", "电脑又死机了，好兄弟这是开启了禅定模式。随便接一句梗。", reply, False, False),
        ("literal", "", "请原样回复：路还很长，路还很长。", reply, True, False),
        ("correction", "约在周三，地点北门。", "不是周三，是周四，地点还没变。帮我确认一下。", reply, False, False),
        ("short", "", "终于考完了！不用分析，就聊一句。", reply, False, False),
        ("uncertain", "", "朋友这两天没回我消息，也不知道怎么了。", reply, False, False),
        ("draft-role", "", "以我的身份给主办方说临时无法赴约，理由不要编。", draft, False, False),
    ]
    system = "用自然、简短、准确的中文回应。没有依据的事实不要编造。"
    manifest = {
        "model": "Qwen2.5-1.5B-Instruct-Q4_K_M",
        "seed": 42,
        "max_tokens": 64,
        "system": system,
        "cases": [
            {
                "id": cid,
                "prior_user": prior,
                "query": query,
                "frame": asdict(frame),
                "protected": protected,
                "no_agenda": no_agenda,
            }
            for cid, prior, query, frame, protected, no_agenda in cases
        ],
        "rules": "Candidate abstentions are not corrected answers; all raw outputs retained. Human review not done.",
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    opener = build_opener(ProxyHandler({}))
    rows = []
    for cid, prior, query, frame, protected, no_agenda in cases:
        msgs = [{"role": "system", "content": system}]
        if prior:
            msgs.append({"role": "user", "content": prior})
        msgs.append({"role": "user", "content": query})
        body = {"model": "qwen-local", "messages": msgs, "temperature": 0, "seed": 42, "max_tokens": 64}
        req = Request(
            f"http://127.0.0.1:{args.port}/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        start = time.perf_counter_ns()
        with opener.open(req, timeout=180) as stream:
            data = json.loads(stream.read())
        latency_ms = (time.perf_counter_ns() - start) // 1000000
        (root / f"{cid}.provider.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
        raw = data["choices"][0]["message"]["content"]
        start = time.perf_counter_ns()
        reviewed = review_without_generation(
            query,
            raw,
            frame,
            authorized=True,
            protected=protected,
            no_agenda_supplied=no_agenda,
            previous_user_text=prior,
            critical_gate=True,
        )
        record = {
            "case": cid,
            "raw": raw,
            "candidate": asdict(reviewed),
            "provider_id": data["id"],
            "usage": data.get("usage"),
            "finish_reason": data["choices"][0]["finish_reason"],
            "latency_ms": latency_ms,
            "review_us": (time.perf_counter_ns() - start) // 1000,
            "input_digest": hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest(),
            "additional_calls": 0,
        }
        rows.append(record)
        (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
        print(cid, record["finish_reason"], record["usage"], reviewed.repairs, reviewed.withheld, flush=True)
    usage = [row["usage"] for row in rows]
    report = {
        "cases": len(rows),
        "provider_calls": len({row["provider_id"] for row in rows}),
        "total_tokens_both_arms": sum(x["total_tokens"] for x in usage),
        "additional_model_tokens": 0,
        "changed": sum(row["raw"] != row["candidate"]["text"] for row in rows),
        "withheld": sum(row["candidate"]["withheld"] for row in rows),
        "truncated": sum(row["finish_reason"] == "length" for row in rows),
        "human_naturalness_verified": False,
        "promoted": False,
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
