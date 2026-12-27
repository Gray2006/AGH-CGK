"""Validate the fixed synthetic timeline, then count observable outcomes only."""

import json
import re
import sys
from pathlib import Path

from agh_cgk.user_relation.initiative import LABELS
from longitudinal_outreach import SESSIONS


def summarize(rows, *, sessions=SESSIONS):
    if len(rows) != 4 * len(sessions):
        raise ValueError("incomplete timeline")
    messages = []
    drafts = []
    for i, row in enumerate(rows):
        session, turn = divmod(i, 4)
        day, key, _, signal, first, second, topic = sessions[session]
        expected = (first, second, f"你还记得我之前谈到{topic}时的心情吗？", None)[turn]
        if (row["session"], row["day"], row["turn"], row["query"]) != (session + 1, day, turn + 1, expected):
            raise ValueError("unexpected session, turn, day or input")
        if row.get("synthetic_feedback") != (signal if turn == 0 else None):
            raise ValueError("feedback mismatch")
        if any(type(row[k]) is not int or row[k] < 0 for k in ("calls", "input_tokens", "output_tokens")):
            raise ValueError("invalid usage")
        if (row["calls"] == 0) != (row["input_tokens"] + row["output_tokens"] == 0):
            raise ValueError("missing or inconsistent usage")
        if turn == 2 and row["calls"]:
            raise ValueError("recall should not invoke a model")
        if turn != 3:
            if not row["reply"].strip():
                raise ValueError("empty response")
            continue
        if row["event"] != key or row["calls"] != 1 or not row["draft"].strip():
            raise ValueError("missing scheduled draft")
        drafts.append(row["draft"])
        if row["status"] == "sent" and LABELS[key] in row["reply"]:
            messages.append(row["reply"])
        elif row["status"] != "draft_rejected" or row["reply"]:
            raise ValueError("invalid delivery record")
    return {
        **{key: sum(row[key] for row in rows) for key in ("calls", "input_tokens", "output_tokens")},
        "drafts": len(drafts),
        "captured": len(messages),
        "rejected": len(drafts) - len(messages),
        "exact_repeated_messages": len(messages) - len(set(messages)),
        "status_questions": sum(bool(re.search("怎么样|如何了", m)) for m in messages),
        "reply_warning_turns": sum(bool(row.get("warnings")) for row in rows),
    }


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        data = [json.loads(line) for line in Path(arg).read_text(encoding="utf-8").splitlines()]
        print(Path(arg).name, json.dumps(summarize(data)))
