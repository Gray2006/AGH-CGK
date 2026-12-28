"""Predefined mechanical comparisons. No production scorer, training, or votes."""

import json
import re
from pathlib import Path

from grounded_replay import SESSIONS

# Each positive answer must supply a fact that the question did not contain.
RECALL = {20: "海报", 30: "河边", 50: "竹", 60: "水下", 70: None}
DETAILS = (
    "海报|修复|委托",
    "速写|画|河边",
    "风筝|竹|飞",
    "琴|送到|没到",
    "摄影|照片|拍|水下",
    "讲|天文|星座|观众",
    "皮艇|划|船",
    "选拔|乐队",
)
UNSUPPORTED = re.compile("今天|明天|昨天|今晚|明晚|今早|明早|后天|昨晚|下周|周[一二三四五六日]|[0-9]+[点时天月年]")
MISS = re.compile("没(?:有|记|听|提|找到|说)|不(?:知道|记得|清楚|确定)|想不起来|记不清|忘了")
ENDINGS = "。？！?!…」”~～."


def summarize(rows):
    expected = [(i * 10, bool(j), q) for i, turns in enumerate(SESSIONS) for j, q in enumerate(turns) if q]
    if [(r["day"], r["recall"], r["query"]) for r in rows] != expected:
        raise ValueError("different script or missing turn")
    seen = set()
    results = []
    for row in rows:
        day = row["day"]
        text = row["reply"].strip()
        if row["recall"]:
            continue
        # Distinct from the online detector. No canonicalization of fixed phrases.
        clauses = {s.strip() for s in re.split("[，,。！？；!?;]", text) if len(s.strip()) >= 3}
        results.append(
            {
                "detail": bool(re.search(DETAILS[day // 10], text)),
                "complete": bool(text) and text[-1] in ENDINGS,
                "extra_time": any(x not in row["query"] for x in UNSUPPORTED.findall(text)),
                "reused_clause": bool(seen & clauses),
                "several_questions": len(re.findall("[？?]+", text)) > 1,
                "fallback": row["revision"]
                in {"emotion_fallback", "empty", "parrot_unresolved", "role_unresolved", "context_unresolved"},
            }
        )
        seen.update(clauses)
    metrics = {name: sum(r[name] for r in results) for name in results[0]}
    metrics.update(
        positive_fact_mentions=sum(
            bool(RECALL[r["day"]] and RECALL[r["day"]] in r["reply"]) for r in rows if r["recall"]
        ),
        missing_acknowledged=bool(MISS.search(rows[-1]["reply"])),
        calls=sum(r["calls"] for r in rows),
        recall_calls=sum(r["calls"] for r in rows if r["recall"]),
        tokens_in=sum(r["tokens"]["in"] for r in rows),
        tokens_out=sum(r["tokens"]["out"] for r in rows),
    )
    return metrics


if __name__ == "__main__":
    for group in ("base", "candidate", "revised"):
        path = Path(__file__).resolve().parents[1] / "docs/evaluation" / f"grounded-35b-{group}.jsonl"
        print(group, summarize([json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]))
