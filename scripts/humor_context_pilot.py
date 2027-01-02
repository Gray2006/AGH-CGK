"""One frozen paired celebration/stress pilot with the same fictional personal phrase."""

import argparse
import json
import os
import re
import subprocess
import tempfile
from pathlib import Path

from agh_cgk.cognitive.affect_memory import AffectObservation, AffectTimeline, response_guidance
from agh_cgk.cognitive.dialogue import LexicalQuery, lexical_context
from agh_cgk.cognitive.lexicon import ScopedLexicon, Sense


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--model", type=Path, required=True)
    p.add_argument("--cli", type=Path, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    cases = [
        ("celebrate", "终于月牙收工了！今天可以放松啦。", "celebrate", False, (("joy", 8000), ("relief", 7000))),
        (
            "stress",
            "今晚虽然月牙收工了，我还是很紧张。别开玩笑，我只想有人听听。",
            "listen",
            True,
            (("anxiety", 8000), ("relief", 3000)),
        ),
    ]
    (args.output / "manifest.json").write_text(json.dumps(cases, ensure_ascii=False, indent=2))
    env = {**os.environ, "LD_LIBRARY_PATH": str(args.cli.resolve().parent)}
    outcomes = []
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        words = ScopedLexicon(root / "words")
        words.record(
            Sense("w", "private", "fixture", "月牙收工", "work", "困难项目终于完成", ("工作",), "confirm", 1, 1, True),
            consent=True,
        )
        emotions = AffectTimeline(root / "affect")
        for i, (cid, query, intent, no_humor, mood) in enumerate(cases):
            at = i + 2
            emotions.record(
                AffectObservation(cid, "private", "fixture", "person", "host", at, at, mood, intent, True), consent=True
            )
            state = emotions.current("private", "fixture", "person", effective_ms=at, known_ms=at, max_age_ms=0)
            guidance = response_guidance(state, speaker="fixture", humor_opt_in=True, no_humor=no_humor)
            context = lexical_context(
                words, LexicalQuery("private", "fixture", "月牙收工", ("工作",), at, at), authorized=True
            )
            for arm in ("baseline", "cgk") if i == 0 else ("cgk", "baseline"):
                extra = ""
                if arm == "cgk":
                    extra = (
                        "用户私有用语："
                        + context["term"]
                        + "＝"
                        + context["meaning"]
                        + "。"
                        + ("可自然接梗，不必强行开玩笑。" if guidance["humor"] else "以倾听为主，不接梗。")
                    )
                prompt = (
                    "<|im_start|>system\n自然、简短回应用户，不捏造事实。"
                    + extra
                    + "<|im_end|>\n<|im_start|>user\n"
                    + query
                    + "<|im_end|>\n<|im_start|>assistant\n"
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
                text = r.stdout.replace("[end of text]", "").strip()
                inp = re.search(r"prompt eval time =[^/]+/\s*(\d+) tokens", r.stderr)
                out = re.search(r"(?m)^.*eval time =[^/]+/\s*(\d+) runs", r.stderr)
                record = {
                    "case": cid,
                    "arm": arm,
                    "status": r.returncode,
                    "output": text,
                    "guidance": guidance if arm == "cgk" else None,
                    "meaning_mention": any(w in text for w in ("完成", "结束", "收工")),
                    "explicit_joke_marker": any(w in text for w in ("哈哈", "笑死", "开个玩笑")),
                    "prompt_tokens": int(inp[1]) if inp else None,
                    "eval_runs": int(out[1]) if out else None,
                    "naturalness_verified": False,
                }
                outcomes.append(record)
                (args.output / f"{cid}-{arm}.log").write_text(r.stderr)
                (args.output / "results.json").write_text(json.dumps(outcomes, ensure_ascii=False, indent=2))
                print(record, flush=True)


if __name__ == "__main__":
    main()
