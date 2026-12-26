"""Score the 32 synthetic turns in a long_chat or skill_probe stdout log."""

import json
import sys
from collections import Counter
from pathlib import Path


def score(lines):
    rows = [json.loads(line) for line in lines if line.startswith("[")]
    turns = [row for row in rows if type(row[0]) is int]
    if [row[0] for row in turns] != list(range(1, 33)):
        raise ValueError("expected exactly 32 ordered turns")
    counts = Counter(row[2] for row in turns)
    return {
        "unique_replies": len(counts),
        "peak_frequency": max(counts.values()),
        "exact_echoes": sum(q == a for _, q, a, _ in turns),
        "alias_hits": [i for i, q, a, _ in turns if i in (9, 15, 23, 30) and "怕" in a and "期待" in a],
    }


if __name__ == "__main__":
    for path in sys.argv[1:]:
        print(path, score(Path(path).read_text(encoding="utf8").splitlines()))
