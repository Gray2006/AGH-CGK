"""Actual local model role/intent comparison; no independent naturalness judgement."""

import argparse
import json
import os
import re
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

from agh_cgk.cognitive.dialogue import DialogueFrame, check_draft_contract, compact_dialogue_hint


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cases = [
        (
            "listen",
            "朋友拿到录取通知，我有点羡慕也替她高兴。别给建议，我只想和你聊聊。",
            DialogueFrame(
                "reply", "assistant", "user", "listen", "user", incompatible_phrases=("我也羡慕", "建议你", "你应该")
            ),
        ),
        (
            "bookmark",
            "我准备送朋友一枚木片书签，请给我一句送礼时说的话。",
            DialogueFrame("draft", "user", "friend", incompatible_phrases=("一本书", "这本书")),
        ),
        (
            "meeting",
            "明天我负责主持例会，帮我写一句开场白，不要虚构议题。",
            DialogueFrame("draft", "user", "colleagues", incompatible_phrases=("作为AI", "作为人工智能")),
        ),
        (
            "mixed",
            "考试通过很开心，但想到下一关又有点慌，先陪我聊聊。",
            DialogueFrame(
                "reply", "assistant", "user", "listen", "user", incompatible_phrases=("我也很慌", "建议你", "你应该")
            ),
        ),
    ]
    (args.output / "manifest.json").write_text(
        json.dumps(
            [{"id": cid, "query": query, "contract": asdict(frame)} for cid, query, frame in cases],
            ensure_ascii=False,
            indent=2,
        )
    )
    env = {**os.environ, "LD_LIBRARY_PATH": str(args.cli.resolve().parent)}
    rows = []
    for i, (cid, query, frame) in enumerate(cases):
        for arm in ("baseline", "cgk") if i % 2 == 0 else ("cgk", "baseline"):
            hint = compact_dialogue_hint(frame, authorized=True) if arm == "cgk" else ""
            prompt = (
                "<|im_start|>system\n用自然、简洁的中文回答。根据用户需求回应，不编造事实。"
                + hint
                + "<|im_end|>\n<|im_start|>user\n"
                + query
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
                    "64",
                    "-c",
                    "1024",
                    "-t",
                    "4",
                ],
                env=env,
                capture_output=True,
                text=True,
                timeout=180,
                check=False,
            )
            output = r.stdout.replace("[end of text]", "").strip()
            inp = re.search(r"prompt eval time =[^/]+/\s*(\d+) tokens", r.stderr)
            generated = re.search(r"(?m)^.*eval time =[^/]+/\s*(\d+) runs", r.stderr)
            receipt = {
                "case": cid,
                "arm": arm,
                "status": r.returncode,
                "output": output,
                "literal_contract": check_draft_contract(frame, output, authorized=True),
                "prompt_tokens": int(inp[1]) if inp else None,
                "eval_runs": int(generated[1]) if generated else None,
                "elapsed_s": round(time.monotonic() - start, 3),
            }
            rows.append(receipt)
            (args.output / f"{cid}-{arm}.log").write_text(r.stderr)
            (args.output / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
            print(receipt, flush=True)


if __name__ == "__main__":
    main()
