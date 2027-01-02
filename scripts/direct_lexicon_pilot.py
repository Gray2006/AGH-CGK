"""Held-out direct personal-memory retrieval pilot, not a natural chat benchmark."""

import argparse
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from agh_cgk.cognitive.dialogue import LexicalQuery, answer_lexical_query
from agh_cgk.cognitive.lexicon import ScopedLexicon, Sense


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cases = [
        ("work", "墨桥", ("工作",), "private", "在工作里我说墨桥是什么意思？", "先检查文件", "resolved"),
        ("game", "墨桥", ("游戏",), "private", "在游戏里我说墨桥是什么意思？", "暂停游戏", "resolved"),
        ("revision", "竹窗", ("学习",), "private", "按我现在的用语，学习时竹窗是什么意思？", "换个例子", "resolved"),
        ("ambiguous", "墨桥", (), "private", "不知道场景时，我说墨桥是什么意思？", "不确定", "ambiguous"),
        ("shared", "墨桥", ("工作",), "shared", "在群聊里我说墨桥是什么意思？", "不确定", "unknown"),
        ("withdrawn", "星梯", ("学习",), "private", "我说星梯是什么意思？", "不确定", "unknown"),
    ]
    (args.output / "manifest.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2))
    results = []
    with tempfile.TemporaryDirectory() as d:
        lex = ScopedLexicon(Path(d) / "lex.sqlite")
        for sense in [
            Sense("1", "private", "user", "墨桥", "work", "先检查文件", ("工作",), "src-a", 1, 1, True),
            Sense("2", "private", "user", "墨桥", "game", "暂停游戏", ("游戏",), "src-a", 1, 1, True),
            Sense("3", "private", "user", "竹窗", "study", "继续看书", ("学习",), "src-b", 1, 1, True),
            Sense("4", "private", "user", "竹窗", "study", "换个例子", ("学习",), "src-b", 5, 6, True),
            Sense("5", "private", "user", "星梯", "study", "整理笔记", ("学习",), "src-c", 1, 1, True),
        ]:
            lex.record(sense, consent=True)
        lex.withdraw("private", "user", "src-c", consent=True)
        # Restart before holdout to exercise actual persistent path.
        lex = ScopedLexicon(Path(d) / "lex.sqlite")
        env = {**os.environ, "LD_LIBRARY_PATH": str(args.cli.resolve().parent)}
        for i, (cid, term, tags, scope, question, expected, state) in enumerate(cases):
            for arm in ("baseline", "direct") if i % 2 == 0 else ("direct", "baseline"):
                start = time.monotonic_ns()
                if arm == "direct":
                    ans = answer_lexical_query(lex, LexicalQuery(scope, "user", term, tags, 10, 10), authorized=True)
                    receipt = {
                        "case": cid,
                        "arm": arm,
                        "state": ans.state,
                        "text": ans.text,
                        "expected": expected,
                        "ok": ans.state == state and expected in ans.text,
                        "model_calls": ans.model_calls,
                        "prompt_tokens": 0,
                        "eval_runs": 0,
                        "elapsed_ms": round((time.monotonic_ns() - start) / 1e6, 3),
                    }
                else:
                    prompt = (
                        "<|im_start|>system\n请根据已知个人用语答复；不确定就说不确定，"
                        "不要凭空假定。请只答词义或不确定。<|im_end|>\n"
                        "<|im_start|>user\n" + question + "<|im_end|>\n<|im_start|>assistant\n"
                    )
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
                    output = r.stdout.replace("[end of text]", "").strip()
                    inp = re.search(r"prompt eval time =[^/]+/\s*(\d+) tokens", r.stderr)
                    out = re.search(r"(?m)^.*eval time =[^/]+/\s*(\d+) runs", r.stderr)
                    receipt = {
                        "case": cid,
                        "arm": arm,
                        "text": output,
                        "expected": expected,
                        "ok": r.returncode == 0 and expected in output,
                        "status": r.returncode,
                        "model_calls": 1,
                        "prompt_tokens": int(inp[1]) if inp else None,
                        "eval_runs": int(out[1]) if out else None,
                        "elapsed_ms": round((time.monotonic_ns() - start) / 1e6, 3),
                    }
                    (args.output / f"{cid}-baseline.log").write_text(r.stderr)
                results.append(receipt)
                (args.output / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
                print(receipt, flush=True)


if __name__ == "__main__":
    main()
