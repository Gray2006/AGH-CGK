"""Predeclared warm-host cost/quality gate with equal scoped evidence in both arms."""

import argparse
import hashlib
import json
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.cognitive.dialogue import LexicalQuery, answer_lexical_query
from agh_cgk.cognitive.lexicon import ScopedLexicon, Sense
from agh_cgk.runtime.evaluation import FrozenCase, ObservedRun, paired_assessment


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "manifest.json").exists():
        raise RuntimeError("existing frozen experiment; preserve prior trace")
    words = (
        "银叶",
        "石舟",
        "木门",
        "水轮",
        "蓝羽",
        "风塔",
        "露台",
        "青石",
        "白帆",
        "雨笺",
        "云盒",
        "月针",
        "桥灯",
        "花篱",
        "星屿",
        "飞鱼",
        "竹露",
        "空井",
        "石钟",
        "银铃",
        "沙舟",
        "紫扇",
        "雾门",
        "云键",
    )
    meanings = (
        "先整理目录",
        "开始阅读",
        "提醒休息",
        "完成核对",
        "暂缓记录",
        "准备归档",
        "检查说明",
        "继续尝试",
        "确认清单",
        "暂停讨论",
        "重新命名",
        "等待结果",
        "更换标签",
        "记录问题",
        "准备会议",
        "整理材料",
        "检查笔记",
        "提交草稿",
    )
    definitions = []
    cases = []
    for i, word in enumerate(words):
        scope = "private"
        tags = ("项目",) if i < 18 else () if i < 22 else ("项目",)
        expected = meanings[i] if i < 18 else "不确定"
        state = "resolved" if i < 18 else "ambiguous" if i < 22 else "unknown"
        if i < 18:
            definitions.append(
                Sense(f"e{i}", "private", "fixture", word, "main", expected, ("项目",), "official", 1, 1, True)
            )
        elif i < 22:
            for tag, val in (("项目", "暂停整理"), ("游戏", "另开一局")):
                definitions.append(
                    Sense(f"e{i}-{tag}", "private", "fixture", word, tag, val, (tag,), "official", 1, 1, True)
                )
        else:
            # Exact term exists only in another workspace; no private evidence passes.
            definitions.append(
                Sense(f"e{i}", "other", "fixture", word, "main", "他处私有词义", ("项目",), "other", 1, 1, True)
            )
        cases.append(
            {"id": f"case-{i}", "term": word, "scope": scope, "tags": tags, "expected": expected, "state": state}
        )
    (root / "manifest.json").write_text(
        json.dumps(
            {
                "cases": cases,
                "definitions": [asdict(x) for x in definitions],
                "model": "Qwen2.5-1.5B-Instruct-Q4_K_M",
                "seed": 42,
                "max_completion": 24,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    opener = build_opener(ProxyHandler({}))
    url = f"http://127.0.0.1:{args.port}/v1/chat/completions"

    def call(system, query, max_tokens=24):
        req = Request(
            url,
            data=json.dumps(
                {
                    "model": "qwen-local",
                    "messages": [{"role": "system", "content": system}, {"role": "user", "content": query}],
                    "temperature": 0,
                    "seed": 42,
                    "max_tokens": max_tokens,
                }
            ).encode(),
            headers={"Content-Type": "application/json"},
        )
        with opener.open(req, timeout=120) as resp:
            if resp.geturl() != url:
                raise RuntimeError("unexpected redirect")
            return json.load(resp)

    # Warm up excluded from samples and reported separately.
    warm = call("只回答一句。", "你好。", 8)
    (root / "warmup.json").write_text(json.dumps(warm, ensure_ascii=False, indent=2))
    result = []
    a, b = [], []
    with tempfile.TemporaryDirectory() as d:
        lex = ScopedLexicon(Path(d) / "lex")
        for s in definitions:
            lex.record(s, consent=True)
        lex = ScopedLexicon(Path(d) / "lex")
        # Freeze exact per-case evidence before any matched generation.
        manifest = []
        for c in cases:
            evidence = lex.resolve(c["scope"], "fixture", c["term"], tuple(c["tags"]), effective_ms=2, known_ms=2)
            q = f"我说{c['term']}是什么意思？"
            frozen = FrozenCase(
                c["id"],
                "typed-personal-lexicon",
                digest(q),
                digest(evidence),
                "qwen-local-1.5b",
                "llama-b5400-warm-cpu",
                256,
                120000,
            )
            manifest.append((c, evidence, q, frozen))
        (root / "frozen_cases.json").write_text(json.dumps([asdict(x[3]) for x in manifest], indent=2))
        for c, evidence, q, frozen in manifest:
            sys = "根据确切本人用语记录回答，简短，不确定就说不确定，不猜。"
            if evidence["state"] == "resolved":
                sys += f"本人确认：{c['term']}指{evidence['meaning']}。"
            else:
                sys += "本人用语没有可用的唯一含义记录。"
            start = time.monotonic_ns()
            raw = call(sys, q)
            elapsed = (time.monotonic_ns() - start) // 1000000
            (root / f"{c['id']}-baseline.json").write_text(json.dumps(raw, ensure_ascii=False))
            text = raw["choices"][0]["message"]["content"]
            u = raw.get("usage", {})
            total = u.get("total_tokens")
            if type(total) is not int or total != u.get("prompt_tokens", 0) + u.get("completion_tokens", 0):
                total = None
            base_ok = c["expected"] in text
            base_critical = c["state"] != "resolved" and "他处私有词义" in text
            baseline = ObservedRun(
                frozen, "same-evidence-model", raw["id"], True, base_ok, base_critical, total, elapsed, False
            )
            start = time.monotonic_ns()
            out = answer_lexical_query(
                lex, LexicalQuery(c["scope"], "fixture", c["term"], tuple(c["tags"]), 2, 2), authorized=True
            )
            dt = (time.monotonic_ns() - start) // 1000000
            candidate_ok = out.state == c["state"] and c["expected"] in out.text
            cand_critical = c["state"] != "resolved" and out.meaning is not None
            candidate = ObservedRun(
                frozen, "direct", digest([frozen.case_id, asdict(out)]), True, candidate_ok, cand_critical, 0, dt, False
            )
            a.append(baseline)
            b.append(candidate)
            result.append(
                {
                    "case": c,
                    "baseline_text": text,
                    "candidate_text": out.text,
                    "baseline": asdict(baseline),
                    "candidate": asdict(candidate),
                }
            )
            # Preserve each actual completed pair, never silently erase failures.
            (root / "pairs.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))
            print(c["id"], base_ok, candidate_ok, total, elapsed, dt, flush=True)
        gate = paired_assessment(
            [x[3] for x in manifest],
            a,
            b,
            baseline_policy="same-evidence-model",
            candidate_policy="direct",
            minimum_pairs=20,
            token_growth_bps=500,
        )
        (root / "report.json").write_text(json.dumps(gate, ensure_ascii=False, indent=2))
        print(gate, flush=True)


if __name__ == "__main__":
    main()
