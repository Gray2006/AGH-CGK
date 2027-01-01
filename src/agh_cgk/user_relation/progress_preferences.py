"""Finite, consented report-order preferences; no free-form prompt storage."""

from __future__ import annotations

import hashlib
import re

SCOPES = ("default", "展会")
ORDERS = {"做了什么": "completed", "还卡在哪": "blocked"}
HINTS = {"completed": "汇报顺序：先说已完成的工作，再说卡点。", "blocked": "汇报顺序：先说卡点，再说已完成的工作。"}


def parse_change(message: str):
    """Conservative full-match commands, not general Mandarin intent detection."""
    if not isinstance(message, str) or len(message) > 100:
        return None
    msg = message.strip().rstrip("。！")
    match = re.fullmatch(r"(?:请)?以后(?:项目)?进展(?:汇报)?时?[，,]?先说(做了什么|还卡在哪)", msg)
    if match:
        return "default", ORDERS[match[1]]
    match = re.fullmatch(r"(?:请)?仅在(展会)汇报时[，,]?先说(做了什么|还卡在哪)", msg)
    if match:
        return match[1], ORDERS[match[2]]
    if msg in ("忘掉进展汇报顺序偏好", "恢复默认进展汇报顺序"):
        return "default", None
    if msg == "撤销展会汇报顺序例外":
        return "展会", None
    return None


def restore(data):
    if not isinstance(data, dict) or set(data) != {"version", "rules"}:
        raise ValueError("invalid report preference")
    v, rules = data["version"], data["rules"]
    if type(v) is not int or not 0 <= v <= 2**53 - 1 or not isinstance(rules, dict) or set(rules) - set(SCOPES):
        raise ValueError("invalid report preference shape")
    for row in rules.values():
        if (
            not isinstance(row, dict)
            or set(row) != {"order", "source_sha256", "version"}
            or row["order"] not in HINTS
            or not isinstance(row["source_sha256"], str)
            or not re.fullmatch("[0-9a-f]{64}", row["source_sha256"])
            or type(row["version"]) is not int
            or not 1 <= row["version"] <= v
        ):
            raise ValueError("invalid report preference row")
    return {"version": v, "rules": {scope: dict(row) for scope, row in rules.items()}}


def changed(state, scope, order, message):
    new = restore(state)
    existing = new["rules"].get(scope)
    if (existing or {}).get("order") == order:
        return new
    new["version"] += 1
    if order is None:
        new["rules"].pop(scope, None)
    else:
        new["rules"][scope] = {
            "order": order,
            "source_sha256": hashlib.sha256(message.encode()).hexdigest(),
            "version": new["version"],
        }
    return restore(new)


def hint(state, message):
    # Only explicit progress query at start; no arbitrary user text becomes instruction.
    if not isinstance(message, str):
        return ""
    first = re.split(r"[。！？?！：:\n]", message.strip(), maxsplit=1)[0]
    if re.fullmatch(r"(?:展会的进展呢|展会进展|汇报展会进展|给我(?:个|一个)展会进展)", first):
        scope = "展会"
    elif re.fullmatch(r"(?:给我(?:个|一个)进展|项目进展(?:呢)?|汇报(?:项目)?进展)", first):
        scope = "default"
    else:
        return ""
    rules = state["rules"]
    row = rules.get(scope) or rules.get("default")
    return HINTS[row["order"]] if row else ""
