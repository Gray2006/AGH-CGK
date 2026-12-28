"""Optional local goal links. The host enables this only with user consent."""

import re

from .initiative import unreliable_memory
from .open_memory import DAY, DENY, key

ROLES = {"朋友", "同事", "家人", "同学", "伴侣", "队友", "室友"}
REASONS = {
    "放松",
    "陪家人",
    "练习表达",
    "锻炼身体",
    "换工作",
    "找工作",
    "参加比赛",
    "挑战自己",
    "培养兴趣",
    "帮助别人",
    "学新技能",
}
STAGES = {"计划", "开始", "搁置", "完成", "放弃"}
LABEL = r"[一-鿿A-Za-z]{2,20}"
PLAN = re.compile(
    rf"(更正一下[，,])?我(?:打算|准备|计划)(?:和(朋友|同事|家人|同学|伴侣|队友|室友)一起)?({LABEL}?)(?:[，,]因为想({LABEL}))?[。！!]?"
)
UPDATE = re.compile(rf"我(?:已经|暂时)?(开始|搁置|完成|放弃)({LABEL})了[。！!]?")
QUESTIONS = {
    "role": rf"我(?:打算|准备|计划)和谁一起({LABEL})[？?]?",
    "reason": rf"(?:你)?还记得我为什么想({LABEL})吗[？?]?",
    "stage": rf"我的({LABEL})计划到哪一步了[？?]?",
}


def valid(data):
    if not isinstance(data, dict) or len(data) > 16:
        return False
    return all(
        isinstance(k, str)
        and re.fullmatch("[a-f0-9]{64}", k)
        and isinstance(v, dict)
        and set(v) == {"role", "reason", "stage", "at"}
        and type(v["at"]) is int
        and 0 <= v["at"] <= 10**14
        and all(
            isinstance(v[field], str) and v[field] in allowed
            for field, allowed in (("role", ROLES | {""}), ("reason", REASONS | {""}), ("stage", STAGES))
        )
        for k, v in data.items()
    )


def active(data, now):
    return {k: v for k, v in data.items() if 0 <= now - v["at"] <= 90 * DAY}


def safe(label):
    return not DENY.search(label) and not re.search(
        "一起|不|如果|可能|也许|假如|和|或者|还是|但是|取消|放弃|还没|之后|再去|忘掉|别记|帮我|告诉|紧张|焦虑|难过|担心|密码|账号|没想好|是否|千万|吗|谁",
        label,
    )


def observe(data, text, now):
    data = active(data, now)
    plan = PLAN.fullmatch(text.strip())
    update = UPDATE.fullmatch(text.strip())
    if plan:
        correction, role, label, reason = plan.groups()
        if reason and reason not in REASONS:
            return data
        stage = "计划"
    elif update:
        stage, label = update.groups()
        correction = role = reason = None
    else:
        return data
    # Relative roles are permitted only inside the explicit first-person frame.
    if not safe(label) or unreliable_memory(label):
        return data
    digest = key(label)
    old = data.get(digest)
    if update and not old:
        return data
    if old and not correction:
        if plan and ((role and old["role"] not in ("", role)) or (reason and old["reason"] not in ("", reason))):
            return data
        if old["stage"] in ("完成", "放弃"):
            return data
        if plan:
            stage = old["stage"]
    if not old and len(data) >= 16:
        del data[min(data, key=lambda k: data[k]["at"])]
    prior = old if old and not correction else {}
    data[digest] = {
        "stage": stage,
        "role": role or prior.get("role", ""),
        "reason": reason or prior.get("reason", ""),
        "at": now,
    }
    return data


def answer(data, query, now):
    for field, pattern in QUESTIONS.items():
        match = re.fullmatch(pattern, query.strip())
        if not match or not safe(match[1]):
            continue
        row = active(data, now).get(key(match[1]))
        if not row:
            return None
        if not row[field]:
            return ("这点我没记清。",)
        if field == "role":
            return (f"你当时说想和{row[field]}一起。", f"和{row[field]}一起。")
        if field == "reason":
            return (f"你说过，是想{row[field]}。", f"当时你想{row[field]}。")
        return {
            "计划": ("上次聊到这件事时，你还在做打算。", "当时还在计划中。"),
            "开始": ("你上次说已经开始了。", "按你上次说的，已经动手了。"),
            "搁置": ("你上次说先搁一搁。", "当时你决定先暂停。"),
            "完成": ("你说已经做完了。", "上回你说已经完成了。"),
            "放弃": ("你说决定放弃这个计划了。", "上次你说不打算继续了。"),
        }[row[field]]
    return None
