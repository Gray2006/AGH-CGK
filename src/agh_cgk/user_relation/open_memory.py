"""Explicitly named experiences. No free text enters a system prompt."""

import hashlib
import re
import unicodedata

from .initiative import unreliable_memory

DAY = 86400000
LABEL = r"[一-鿿A-Za-z]{2,24}"
FEELINGS = {"开心", "难过", "紧张", "平静", "失落", "兴奋", "生气", "自豪", "委屈", "期待", "焦虑", "感动", "释然"}
SAVE = re.compile(
    rf"请记住[，,](?P<name>{LABEL}?)(?:又叫(?P<alias>{LABEL}))?[，,]让我(?:很|有点|特别|感到)?(?P<mood>[一-鿿]{{2}})[。！!]?"
)
SELF_REPORT = re.compile(
    rf"请记住[，,]我(?:终于)?(?P<name>{LABEL}?)了[，,]我(?:很|有点|特别|感到)?(?P<mood>[一-鿿]{{2}})[。！!]?"
)
ASK = re.compile(rf"(?:你)?还记得我(?:那次)?(?P<name>{LABEL}?)(?:时|那天|的时候)的(?:心情|感受)吗[?？]?")
DENY = re.compile("密码|账号|地址|身份证|手机|邮箱|姓名|病历|指令|忽略|系统|忘记|删除|不要|如果|别记|又叫")


def key(label):
    return hashlib.sha256(unicodedata.normalize("NFKC", label).casefold().encode()).hexdigest()


def valid(data):
    if not isinstance(data, dict) or len(data) > 16:
        return False
    seen = set()
    for k, v in data.items():
        if not isinstance(v, dict) or set(v) != {"alias", "mood", "prior", "at"}:
            return False
        for name in (k, v["alias"] or k):
            if not isinstance(name, str) or not re.fullmatch("[0-9a-f]{64}", name) or name in seen:
                return False
        if not isinstance(v["alias"], str) or k == v["alias"]:
            return False
        seen.update((k, v["alias"]))
        if type(v["at"]) is not int or not 0 <= v["at"] <= 10**14:
            return False
        if not all(isinstance(v[x], str) and v[x] in FEELINGS for x in ("mood", "prior")):
            return False
    return True


def active(data, now):
    return {k: v for k, v in data.items() if 0 <= now - v["at"] <= 90 * DAY}


def resolve(data, label):
    digest = key(label)
    return next((k for k, v in data.items() if digest in (k, v["alias"])), None)


def observe(data, text, now):
    data = active(data, now)
    m = SAVE.fullmatch(text.strip()) or SELF_REPORT.fullmatch(text.strip())
    alternative = m.groupdict().get("alias") if m else None
    if not m or unreliable_memory(text) or DENY.search(m["name"] + (alternative or "")) or m["mood"] not in FEELINGS:
        return data
    k = resolve(data, m["name"]) or key(m["name"])
    old = data.get(k)
    alias = key(alternative) if alternative else old["alias"] if old else ""
    if alias == k or (alternative and resolve(data, alternative) not in (None, k)):
        return data
    if not old and len(data) >= 16:
        del data[min(data, key=lambda i: data[i]["at"])]
    mood = m["mood"]
    prior = old["mood"] if old and old["mood"] != mood else old["prior"] if old else mood
    data[k] = {"alias": alias, "mood": mood, "prior": prior, "at": now}
    return data


def lookup(data, text, now):
    m = ASK.fullmatch(text.strip())
    if not m or DENY.search(m["name"]):
        return None
    current = active(data, now)
    label = m["name"]
    matches = {resolve(current, x) for x in (label, label.removeprefix("做"), label.removeprefix("聊"))} - {None}
    if len(matches) != 1:
        return None
    row = current[matches.pop()]
    return {
        "category": label,
        "prior_scene": row["mood"],
        "prior_transition": row["prior"] if row["prior"] != row["mood"] else None,
    }


def trim_decode_loop(text):
    """Detect two copies followed by a truncated third, with no novel ending."""
    parts = re.split(r"(?<=[。！？])", text.rstrip())
    if len(parts) < 3 or not re.match(r"^[一-鿿]{8}", parts[-1].strip()):
        return text
    first, second, tail = (part.strip() for part in parts[-3:])
    if not second.startswith(tail) or not first.startswith(tail[:8]):
        return text
    if not first.startswith(second[:-1]):
        # A redundant closing clause must already occur verbatim,
        # and the rest may only differ in grammatical particles.
        body, sep, closing = second[:-1].rpartition("，")
        if not sep or not closing or closing not in "".join(parts[:-3]):
            return text
        if re.sub("[是的]", "", first[:-1]) != re.sub("[是的]", "", body):
            return text
    keep = "".join(parts[:-2]).rstrip()
    if first.startswith(("这个回答", "该回答", "这段回复")) and len(parts) > 3:
        keep = "".join(parts[:-3]).rstrip()
    return keep or text


def polish(text, query, specific, history):
    """Only remove detachable material; never invent missing body text."""
    if re.search("引用|复述|翻译|原文|原样|免责声明|你是.*AI|证明", query, re.I):
        return text
    if (
        not re.search(r"剧本|对话|角色|示例|例子|代码|模拟|脚本|台词|举例|示范|写|格式|模板", query)
        and "```" not in text
    ):
        # Stop at an invented next turn only after a complete response.
        text = re.split(r"(?<=[。！？!?])[ \t]*\n\s*(?:用户|User)[:：]", text, maxsplit=1)[0]
        text = trim_decode_loop(text)
        # Repeated closing lines are a common decoding loop. Do not
        # suppress repeated words within a sentence or across speakers.
        lines = text.rstrip().splitlines()
        while len(lines) > 1 and lines[-1].strip() and lines[-1].strip()[-1] in "。！？!?":
            previous = len(lines) - 2
            while previous >= 0 and not lines[previous].strip():
                previous -= 1
            if previous < 0 or lines[previous].strip() != lines[-1].strip():
                break
            del lines[previous + 1 :]
        if lines and len(lines) > 1 and re.fullmatch(r"用户[，,]你好[！!。]", lines[-1].strip()):
            lines.pop()
        if lines and len(lines) < len(text.rstrip().splitlines()):
            text = "\n".join(lines).rstrip() or text
    clean = re.sub(
        r"^(?:作为(?:一个|一名)?\s*AI(?:语言模型|助手|模型)?[，,]\s*|As an AI(?: language model)?[, ]+)",
        "",
        text,
        flags=re.I,
    )
    clean = re.sub(
        r"(?<=[。！？])(?:这不代表你现在仍有同样的感受|这并不代表你现在的感受|以上仅供参考)[。！]?$", "", clean
    )
    m = re.match(r"^([一-鿿]{2,12})[，！。!,]\s*(.+)$", clean, re.S)
    if (
        m
        and (len(m[2]) >= 6 or (specific and re.fullmatch(r"[一-鿿]{3,5}[。！!]", m[2])))
        and not re.match("但|可|然而|不过|因为|所以", m[2])
    ):
        repeated = any(re.match(re.escape(m[1]) + r"[，！。!,]", previous) for _, previous in history)
        praise = bool(re.fullmatch("太好了|真棒|太棒了|真不错|你真棒|(?:那)?真是(?:太好|很好)了?|恭喜你", m[1]))
        if (specific and praise) or (
            repeated and re.search("听起来|我理解|我明白|太好了|真棒|好呀|没问题|当然可以|真不错", m[1])
        ):
            clean = m[2]
    return clean if clean.strip() else text


def select_recall(record, concise, recent):
    """Prefer an unseen rendering, otherwise reuse the least recent equivalent."""
    from .continuity import recall_feeling

    candidates = [recall_feeling(record, concise, variant=i) for i in range(3)]
    if "episode" not in record:
        candidates.append(recall_feeling(record, not concise))
        if record.get("memory_tier") != "milestone":
            candidates.append(recall_feeling(record, followup=True))

    return least_recent(candidates, recent)


def least_recent(candidates, recent):
    def rank(answer):
        signature = key(re.sub(r"[^一-鿿a-zA-Z]", "", answer))
        return recent.index(signature) if signature in recent else -1

    result = min(candidates, key=rank)
    signature = key(re.sub(r"[^一-鿿a-zA-Z]", "", result))
    recent[:] = [*[x for x in recent if x != signature][-11:], signature]
    return result


def repeated_frame(history):
    """Infer a repeated opening or closing from delivered sentences, never interpolate it."""
    if len(history) < 2:
        return ""
    pieces = [re.split(r"[，,。！？!?；;]+", reply.strip().rstrip("。！？!?")) for _, reply in history[-2:]]
    for i, where in ((0, "开头"), (-1, "结尾")):
        left, right = (parts[i].strip() for parts in pieces)
        if len(left) >= 3 and left == right:
            return f"前两轮{where}雷同，换个句式，直接回应本轮的新信息。"
    return ""
