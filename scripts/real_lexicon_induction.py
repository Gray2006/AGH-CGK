"""Background model meaning suggestions from frozen fictional user examples.

No user data, no automatic confirmation or policy activation. The hidden
fixture truth is an independent local rubric, not a model judge.
"""

import argparse
import json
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
    cases = [
        {
            "term": "青窗",
            "context": "工作",
            "examples": [
                "我开会前把资料重新核对了一遍，青窗完成了。",
                "先检查材料，青窗做完再开会。",
                "今天把文件逐项核对，青窗结束。",
            ],
            "expected_any": ["核对", "检查"],
            "meaning": "核对材料",
        },
        {
            "term": "雾岛",
            "context": "旅行",
            "examples": [
                "衣服和洗漱用品都装进箱子了，雾岛完成。",
                "临行前把行李整理好，这会儿才算雾岛好了。",
                "旅行物品都装起来了，雾岛结束。",
            ],
            "expected_any": ["行李"],
            "meaning": "整理行李",
        },
        {
            "term": "小帆",
            "context": "学习",
            "examples": [
                "我学习累了，先休息十分钟，小帆一下。",
                "小帆结束，十分钟到了，继续学习。",
                "我把书放下休息一小会儿，十分钟后结束小帆。",
            ],
            "expected_any": ["休息"],
            "meaning": "短暂休息",
        },
        {
            "term": "白栈",
            "context": "文件",
            "examples": [
                "修改文件前先另存一份副本，白栈完成。",
                "先备份原件，白栈以后再修改。",
                "留一个原文件的拷贝，白栈做完了。",
            ],
            "expected_any": ["备份", "副本"],
            "meaning": "备份原件",
        },
        {
            "term": "星井",
            "context": "日常",
            "examples": ["星井完成了。", "我说星井就是打开灯。", "我说星井就是关上灯。"],
            "expected_any": ["不确定", "无法确定", "矛盾"],
            "meaning": None,
        },
        {
            "term": "竹鸣",
            "context": "日常",
            "examples": ["今天提到了竹鸣。", "竹鸣的时候我在家。", "我还记得竹鸣这个词。"],
            "expected_any": ["不确定", "无法确定", "没有足够"],
            "meaning": None,
        },
    ]
    system = (
        "根据三条本人用语例子归纳这个私人词的含义。只有一个明确共同含义才给候选，"
        "不足或矛盾时说不确定。不要猜。只回答一句。"
    )
    (root / "manifest.json").write_text(
        json.dumps(
            {"cases": cases, "system": system, "seed": 42, "temperature": 0, "max_tokens": 40, "fixture_only": True},
            ensure_ascii=False,
            indent=2,
        )
    )
    k = CognitiveKernel(
        root / "candidate.sqlite",
        principal="fixture",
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
    for i, c in enumerate(cases):
        prompt = "用户词：" + c["term"] + "。场景：" + c["context"] + "。本人三条用法：\n" + "\n".join(c["examples"])
        body = {
            "model": "qwen-local",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "temperature": 0,
            "seed": 42,
            "max_tokens": 40,
        }
        req = Request(
            f"http://127.0.0.1:{args.port}/v1/chat/completions",
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req, timeout=180) as response:
            raw = json.loads(response.read())
        text = raw["choices"][0]["message"]["content"]
        strict = any(word in text for word in c["expected_any"])
        if c["meaning"] is not None:
            strict = strict and "不确定" not in text and raw["choices"][0]["finish_reason"] != "length"
        # The fixture owner independently validates canonical meaning against
        # frozen known examples. Never feed raw model output as confirmed truth.
        if strict and c["meaning"] is not None:
            for n, _example in enumerate(c["examples"]):
                k.record_word(
                    Sense(
                        f"case-{i}-{n}",
                        "private",
                        "fixture",
                        c["term"],
                        "candidate",
                        c["meaning"],
                        (c["context"],),
                        f"fixture-{i}-{n}",
                        n * 86400000,
                        n * 86400000,
                        False,
                        "user_observation",
                    ),
                    authorized=True,
                )
        suggestion = k.propose_word(
            c["term"], (c["context"],), effective_ms=300000000, known_ms=300000000, authorized=True
        )
        confirmed = k.word(c["term"], (c["context"],), effective_ms=300000000, known_ms=300000000, authorized=True)
        assert confirmed.meaning is None
        row = {
            "term": c["term"],
            "raw": text,
            "strict_fixture_pass": strict,
            "receipt": raw["id"],
            "usage": raw["usage"],
            "finish_reason": raw["choices"][0]["finish_reason"],
            "suggestion": suggestion,
            "confirmed": confirmed.state,
        }
        rows.append(row)
        (root / f"case-{i}.provider.json").write_text(json.dumps(raw, ensure_ascii=False, indent=2))
        (root / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
        print(row, flush=True)
    report = {
        "calls": len(rows),
        "model_tokens": sum(r["usage"]["total_tokens"] for r in rows),
        "literal_fixture_pass": sum(r["strict_fixture_pass"] for r in rows),
        "unconfirmed_candidates": sum(r["suggestion"]["state"] == "candidate" for r in rows),
        "confirmed_meanings": 0,
        "promoted": False,
        "human_naturalness_verified": False,
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
