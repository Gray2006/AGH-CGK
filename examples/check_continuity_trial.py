"""Offline transcript validation. Keyword counts cannot measure user satisfaction."""

import json
from pathlib import Path

from check_longitudinal import summarize
from check_social import EXPECTED
from continuity_trial import ORIGINAL, SESSIONS


def measure(path, extended):
    rows = list(map(json.loads, path.read_text(encoding="utf-8").splitlines()))
    result = summarize(rows, sessions=SESSIONS if extended else ORIGINAL)
    expected = (
        (*EXPECTED, ("家人", "开心"), ("演讲", "紧张"), ("面试", "平静"), ("面试", "平静")) if extended else EXPECTED
    )
    recalls = rows[2::4]
    replies = [row for row in rows if row["turn"] < 3]
    result["hits"] = sum(
        topic in row["reply"] and feeling in row["reply"].split("后来")[-1]
        for row, (topic, feeling) in zip(recalls, expected, strict=True)
    )
    result["disclaimers"] = sum("不代表你现在" in r["reply"] or "不能据此判断" in r["reply"] for r in recalls)
    result["opener"] = sum(r["reply"].startswith("太好了") for r in replies)
    result["loops"] = sum("decoding_loop" in r["warnings"] for r in replies)
    result["interview"] = "面试" in rows[17]["reply"]
    result["at_limit"] = sum(r["output_tokens"] == 48 for r in replies)
    if extended:
        result["speech"] = "演讲" in rows[45]["reply"]
        answer = recalls[-1]["reply"]
        result["correction"] = 0 <= answer.find("紧张") < answer.find("平静")
    return result


def compare():
    root = Path(__file__).resolve().parents[1] / "docs" / "evaluation"
    return {
        name: measure(root / (name + ".jsonl"), "16b" in name)
        for name in (
            "social-14b-candidate",
            "continuity-14b-candidate",
            "continuity-16b-base",
            "continuity-16b-candidate",
        )
    }


if __name__ == "__main__":
    print(json.dumps(compare(), indent=2))
