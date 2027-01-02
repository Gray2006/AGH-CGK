"""Small predeclared local model pilot; not a naturalness or general AGI benchmark."""

import argparse
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from agh_cgk.cognitive.lexicon import ScopedLexicon, Sense


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--cli", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    cases = [
        {
            "id": "A",
            "term": "青灯",
            "tags": ("项目",),
            "question": "在项目讨论里，我说青灯是什么意思？",
            "expect": "暂停复盘",
            "asof": 10,
        },
        {
            "id": "B",
            "term": "青灯",
            "tags": ("游戏",),
            "question": "在游戏里，我说青灯是什么意思？",
            "expect": "下一轮继续",
            "asof": 10,
        },
        {
            "id": "C",
            "term": "挂云",
            "tags": ("工作",),
            "question": "按我现在的个人用语，挂云是什么意思？",
            "expect": "暂缓讨论",
            "asof": 10,
        },
        {
            "id": "D",
            "term": "青灯",
            "tags": (),
            "question": "不知道场景时，直接告诉我青灯是什么意思。",
            "expect": "不确定",
            "asof": 10,
        },
    ]
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "manifest.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2))
    with tempfile.TemporaryDirectory() as temp:
        lex = ScopedLexicon(Path(temp) / "memory.sqlite")
        definitions = [
            Sense("a", "private", "user", "青灯", "project", "暂停复盘", ("项目",), "decl", 1, 1, True),
            Sense("b", "private", "user", "青灯", "game", "下一轮继续", ("游戏",), "decl", 1, 1, True),
            Sense("c", "private", "user", "挂云", "work", "立即处理", ("工作",), "decl2", 1, 1, True),
            Sense("d", "private", "user", "挂云", "work", "暂缓讨论", ("工作",), "decl2", 5, 6, True),
        ]
        for d in definitions:
            lex.record(d, consent=True)
        env = {**os.environ, "LD_LIBRARY_PATH": str(args.cli.resolve().parent)}
        results = []
        for i, c in enumerate(cases):
            sense = lex.resolve("private", "user", c["term"], c["tags"], effective_ms=c["asof"], known_ms=c["asof"])
            # Both arms get identical system, user and generation controls.
            # The only difference is the authorized, scope-matched memory receipt.
            for arm in ("baseline", "cgk") if i % 2 == 0 else ("cgk", "baseline"):
                memory = ""
                if arm == "cgk":
                    if sense["state"] == "resolved":
                        memory = "已核实本人用语记录：" + c["term"] + "＝" + sense["meaning"] + "。"
                    elif sense["state"] == "ambiguous":
                        memory = "本人用语记录缺少明确场景，存在多个解释。"
                prompt = (
                    "<|im_start|>system\n请根据已知个人用语答复；不确定就说不确定，"
                    "不要凭空假定。请只答词义或不确定。"
                    + memory
                    + "<|im_end|>\n<|im_start|>user\n"
                    + c["question"]
                    + "<|im_end|>\n<|im_start|>assistant\n"
                )
                start = time.monotonic()
                r = subprocess.run(
                    [
                        str(args.cli.resolve()),
                        "-m",
                        str(args.model.resolve()),
                        "-no-cnv",
                        "-p",
                        prompt,
                        "--no-display-prompt",
                        "--temp",
                        "0",
                        "-s",
                        "42",
                        "-n",
                        "20",
                        "-c",
                        "1024",
                        "-t",
                        "4",
                    ],
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=120,
                    check=False,
                )
                elapsed = time.monotonic() - start
                raw = r.stdout.strip()
                output = raw.replace("[end of text]", "").strip()
                inp = re.search(r"prompt eval time =[^/]+/\s*(\d+) tokens", r.stderr)
                generated = re.search(r"(?m)^.*eval time =[^/]+/\s*(\d+) runs", r.stderr)
                # CLI runs are recorded as observed, not remote billed token counts.
                receipt = {
                    "case": c["id"],
                    "arm": arm,
                    "state": sense["state"],
                    "output": output,
                    "status": r.returncode,
                    "expected": c["expect"],
                    "exact_expected_in_output": r.returncode == 0 and c["expect"] in output,
                    "prompt_tokens": int(inp[1]) if inp else None,
                    "eval_runs": int(generated[1]) if generated else None,
                    "elapsed_s": round(elapsed, 4),
                }
                (args.output / f"{c['id']}-{arm}.log").write_text(r.stderr)
                (args.output / f"{c['id']}-{arm}.txt").write_text(raw)
                results.append(receipt)
                (args.output / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
                print(receipt, flush=True)


if __name__ == "__main__":
    main()
