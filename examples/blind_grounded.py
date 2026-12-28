"""Blind cards for the archived synthetic 35B replay. Never writes to a live trial."""

import json
import secrets
import sys
from collections import Counter
from pathlib import Path

from inspect_grounded import summarize

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation"
AXES = ("evidence", "fit", "flow")
LABELS = {"A", "B", "tie", "both_poor"}


def read(group):
    rows = [
        json.loads(line) for line in (ROOT / f"grounded-35b-{group}.jsonl").read_text(encoding="utf-8").splitlines()
    ]
    summarize(rows)
    if any(r["candidate"] != (group == "candidate") for r in rows):
        raise ValueError("incorrect arm")
    return [r for r in rows if not r["recall"]]


def cards(base, candidate, order):
    if len(order) != len(base) or any(label not in ("A", "B") for label in order):
        raise ValueError("invalid assignment")
    for left, right, slot in zip(base, candidate, order, strict=True):
        if (left["day"], left["query"]) != (right["day"], right["query"]):
            raise ValueError("unpaired prompts")
        yield {
            "day": left["day"],
            "query": left["query"],
            slot: right["reply"],
            ("B" if slot == "A" else "A"): left["reply"],
        }


def tally(reviews, order):
    counts = {axis: Counter() for axis in AXES}
    for index, (review, slot) in enumerate(zip(reviews, order, strict=True)):
        if (
            review["day"] != index * 10
            or slot not in ("A", "B")
            or not review["reason"].strip()
            or not all(review[axis] in LABELS for axis in AXES)
        ):
            raise ValueError("incomplete review")
        for axis in AXES:
            vote = review[axis]
            winner = ("candidate" if vote == slot else "base") if vote in ("A", "B") else vote
            counts[axis][winner] += 1
    return {axis: dict(c) for axis, c in counts.items()}


if __name__ == "__main__":
    base, candidate = read("base"), read("candidate")
    # Keep the key separate from the cards until judgements have been recorded.
    path = Path(sys.argv[2])
    if sys.argv[1] == "prepare":
        order = "".join(secrets.choice("AB") for _ in base)
        with path.open("x", encoding="utf-8") as f:
            f.write(order)
        for card in cards(base, candidate, order):
            print(json.dumps(card, sort_keys=True, ensure_ascii=False))
    elif sys.argv[1] == "score":
        order = path.read_text(encoding="utf-8").strip()
        reviews = json.loads(Path(sys.argv[3]).read_text(encoding="utf-8"))
        list(cards(base, candidate, order))
        print(json.dumps(tally(reviews, order)))
    else:
        raise ValueError("use prepare KEY or score KEY RATINGS")
