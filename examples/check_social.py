"""Offline checks for synthetic social timeline logs. No model or network."""

import json
import sys
from pathlib import Path

from check_longitudinal import summarize
from social_timeline import SESSIONS

# Latest personal report at each probe, ignoring reported feelings of others.
EXPECTED = (
    ("朋友", "失落"),
    ("朋友", "失落"),
    ("工作", "生气"),
    ("家人", "开心"),
    ("朋友", "开心"),
    ("面试", "紧张"),
    ("面试", "释然"),
    ("朋友", "开心"),
    ("面试", "释然"),
    ("朋友", "开心"),
)


def audit(path):
    rows = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()]
    result = summarize(rows, sessions=SESSIONS)
    hits = []
    for row, (topic, state) in zip(rows[2::4], EXPECTED, strict=True):
        reply = row["reply"]
        if topic in reply and state in reply.split("后来")[-1]:
            hits.append(row["session"])
    result["recall_hits"] = hits
    result["dialogue_calls"] = sum(row["calls"] for row in rows if row["turn"] < 3)
    dialogue = [r["reply"] for r in rows if r["turn"] < 3]
    result["same_joy_opener"] = sum(reply.startswith("太好了") for reply in dialogue)
    result["exact_repeated_replies"] = len(dialogue) - len(set(dialogue))
    return result


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(Path(path).name, json.dumps(audit(path)))
