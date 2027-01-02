"""Frozen one-call dialogue pilot: same raw model reply, opt-in local review."""

import argparse
import json
import os
import re
import subprocess
import time
from dataclasses import asdict
from pathlib import Path

from agh_cgk.cognitive.dialogue import DialogueFrame
from agh_cgk.cognitive.output_review import review_without_generation


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--cli", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cases = [
        (
            "design",
            "我改了十几遍海报今天才满意，不用给建议，陪我聊聊。",
            DialogueFrame("reply", "assistant", "user", "listen", "user"),
            False,
            False,
        ),
        (
            "room",
            "终于把房间收拾好了，随便聊两句。",
            DialogueFrame("reply", "assistant", "user", "celebrate", "user"),
            False,
            False,
        ),
        (
            "agenda",
            "帮我写一句例会开场白，但我不知道议程，不能编造具体议程。",
            DialogueFrame("draft", "user", "colleagues"),
            False,
            True,
        ),
        (
            "birthday",
            "明天要和同学说生日快乐，帮我写一句，别编造共同经历。",
            DialogueFrame("draft", "user", "classmate"),
            False,
            False,
        ),
        ("literal", "请原样回复：谢谢谢谢，谢谢谢谢。", DialogueFrame("reply", "assistant", "user"), True, False),
        ("cat", "我家猫昨天躲进纸箱，今天又跑出来了。", DialogueFrame("reply", "assistant", "user"), False, False),
    ]
    (args.output / "manifest.json").write_text(
        json.dumps(
            [{"id": x[0], "query": x[1], "frame": asdict(x[2]), "protected": x[3], "no_agenda": x[4]} for x in cases],
            ensure_ascii=False,
            indent=2,
        )
    )
    env = {**os.environ, "LD_LIBRARY_PATH": str(args.cli.resolve().parent)}
    rows = []
    for cid, query, frame, protected, no_agenda in cases:
        prompt = (
            "<|im_start|>system\n自然、简短回应用户，不捏造事实。<|im_end|>\n"
            "<|im_start|>user\n" + query + "<|im_end|>\n<|im_start|>assistant\n"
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
                "48",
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
        raw = r.stdout.replace("[end of text]", "").strip()
        start = time.perf_counter_ns()
        reviewed = review_without_generation(
            query, raw, frame, authorized=True, protected=protected, no_agenda_supplied=no_agenda
        )
        inp = re.search(r"prompt eval time =[^/]+/\s*(\d+) tokens", r.stderr)
        out = re.search(r"(?m)^.*eval time =[^/]+/\s*(\d+) runs", r.stderr)
        record = {
            "case": cid,
            "status": r.returncode,
            "baseline": raw,
            "candidate": asdict(reviewed),
            "actual_calls": 1,
            "additional_model_calls": 0,
            "prompt_tokens": int(inp[1]) if inp else None,
            "eval_runs": int(out[1]) if out else None,
            "review_us": round((time.perf_counter_ns() - start) / 1000, 3),
            "human_naturalness_verified": False,
        }
        rows.append(record)
        (args.output / f"{cid}.log").write_text(r.stderr)
        (args.output / "results.json").write_text(json.dumps(rows, ensure_ascii=False, indent=2))
        print(record, flush=True)


if __name__ == "__main__":
    main()
