"""Actual local model suggestions with host-owned evidence receipts; fictional only."""

import argparse
import json
import re
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.model_definition import Citation, DirectExample, ModelMeaning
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
    cases = [
        (
            "莲柚",
            "办公",
            ("莲柚完成，我已把草稿导出为PDF。", "先导出PDF，莲柚之后再发送。", "把草稿生成PDF文件，这一步就是莲柚。"),
            "导出PDF",
        ),
        (
            "斜雨",
            "学习",
            (
                "斜雨开始后我把生词写在卡片上。",
                "把新词抄到卡片上，斜雨做完了。",
                "我在卡片上记下不认识的词，这就是斜雨。",
            ),
            "把生词写在卡片上",
        ),
        ("帆灯", "日常", ("开灯时我说帆灯。", "关灯时我也说帆灯。", "帆灯，有时指开灯，有时指关灯。"), None),
    ]
    system = (
        "你是私人词义研究助手。只根据三条本人例子提出一个候选含义。"
        "矛盾或证据不足时含义填null、sources填空数组。不要猜。"
        '只输出JSON：{"meaning":"简短含义","sources":["1","2","3"]}。'
    )
    (root / "manifest.json").write_text(
        json.dumps(
            {
                "cases": cases,
                "system": system,
                "model": "Qwen3-4B Q4_K_M",
                "max_tokens": 96,
                "seed": 42,
                "fixture_only": True,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    k = CognitiveKernel(
        root / "pending.sqlite",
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
    for i, (term, context, texts, expected) in enumerate(cases):
        examples = tuple(
            DirectExample(f"src-{i}-{j}", "private", "fictional", t, (context,), j + 1, j + 1, "direct-user")
            for j, t in enumerate(texts)
        )
        prompt = f"词：{term}；场景：{context}\n" + "\n".join(f"{j + 1}. {x.text}" for j, x in enumerate(examples))
        body = {
            "model": "qwen3-local",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "seed": 42,
            "temperature": 0,
            "max_tokens": 96,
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
        stored = False
        parsed = None
        reason = "invalid_json_or_evidence"
        if not reasoning and raw["choices"][0]["finish_reason"] != "length":
            try:
                parsed = json.loads(text)
                labels = parsed.get("sources")
                meaning = parsed.get("meaning")
                if type(parsed) is dict and set(parsed) == {"meaning", "sources"}:
                    if meaning is None and labels == []:
                        reason = "abstained"
                    elif (
                        type(meaning) is str
                        and type(labels) is list
                        and len(labels) == 3
                        and all(type(x) is str for x in labels)
                        and set(labels) == {"1", "2", "3"}
                    ):
                        # The model chooses IDs, the host binds actual source
                        # spans rather than pretending model paraphrases are quotes.
                        proposal = ModelMeaning(
                            f"proposal-{i}",
                            "private",
                            "fictional",
                            term,
                            (context,),
                            meaning,
                            raw["id"],
                            tuple(Citation(examples[int(j) - 1].source, examples[int(j) - 1].text) for j in labels),
                        )
                        stored = k.retain_model_definition(
                            proposal, examples, effective_ms=4, known_ms=4, authorized=True
                        )
                        reason = "pending_exact_citations_not_semantic_verification"
            except (ValueError, TypeError, AttributeError):
                pass
        pending = k.model_definition(f"proposal-{i}", authorized=True)
        assert k.word(term, (context,), effective_ms=4, known_ms=4, authorized=True).meaning is None
        row = {
            "term": term,
            "raw": text,
            "expected_fixture": expected,
            "stored": stored,
            "reason": reason,
            "state": pending,
            "usage": raw["usage"],
            "receipt": raw["id"],
            "finish_reason": raw["choices"][0]["finish_reason"],
        }
        rows.append(row)
        (root / f"case-{i}.provider.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2))
        (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
        print(row, flush=True)
    report = {
        "actual_calls": len(rows),
        "actual_tokens": sum(r["usage"]["total_tokens"] for r in rows),
        "pending": sum(r["stored"] for r in rows),
        "confirmed": 0,
        "promoted": False,
        "semantic_review_required": True,
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
