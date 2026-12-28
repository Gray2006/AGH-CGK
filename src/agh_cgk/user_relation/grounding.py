"""Local checks for conversational drafts. No generated judge or composite naturalness score."""

import re
from itertools import chain

from .open_memory import key
from .semantic import generic_motif

# These are evidence tests, not a vocabulary of allowed topics or responses.
_TIME = re.compile(
    r"今天|今晚|今早|明天|明晚|明早|后天|昨天|昨晚|下周[一二三四五六日天]?|周[一二三四五六日天]|"
    r"星期[一二三四五六日天]|下个月|(?:上午|下午|晚上)?[零一二两三四五六七八九十百0-9]{1,4}(?:点钟?|月|号|年|分钟|小时|公里)"
)
_ATTRIBUTED = re.compile(
    r"你(?:刚才|之前|上次|曾经|先前|刚刚|前面|刚)?(?:说过|提到过?|提过|谈到|告诉过我|和我说过)"
    r"[的了，,：: ]*([^，。？！；,?!;\n]{2,36})"
)
_LISTEN = re.compile(
    r"只想(?:说|聊|倾诉|吐槽)|(?:听我说|听我讲)(?:就好|就行)|(?:别|不要|不用|不需要).{0,5}(?:建议|办法|方案|分析)"
)
_ADVICE = re.compile(
    r"你(?:可以(?!说|接着|讲|继续|慢慢)|应该|得|不妨|最好)|建议你|试着|不如先|第一步|可以先|试试看|试试把"
)
_SPLIT = re.compile(r"[，,。！？；.!?;\n]+")
_SOFT = re.compile("^(?:其实|那就|这次|所以|先|你可以|就)|[呀啊呢吧啦哦嘛哈]+$")
_EXCLUDE = re.compile(r"引用|复述|原文|扮演|编写|小说|示范|模拟|翻译|对话脚本|逐字|故事创作|假设|写一")
SIGNALS = frozenset(("time", "attribution", "repetition", "advice", "question_load", "echo", "unfinished", "generic"))
CRITICAL = frozenset(("time", "attribution", "advice"))
GUIDE = (
    "先抓住这次话里有依据的一点。没说的时间、地点、经历不要补全，也别假装曾听过。接住这次的感受，省去惯用的安慰结尾。"
)


def eligible(query):
    return bool(re.search("[一-鿿]", query) and not _EXCLUDE.search(query))


def _clean(text):
    return re.sub(r"\W+", "", text).casefold()


def _units(text):
    return {text[i : i + 2] for i in range(len(text) - 1)}


def signatures(text):
    """Short clause and stock-family fingerprints, never raw text."""
    for part in _SPLIT.split(text[:1024]):
        clean = _SOFT.sub("", _clean(part))
        if 3 <= len(clean) <= 22:
            yield key(clean)
        if motif := generic_motif(clean):
            yield key("motif:" + motif)


def recent(traces):
    return set(chain.from_iterable(row["parts"] for row in list(traces.values())[-5:]))


def issues(query, reply, seen=(), previous=""):
    flags = set()
    evidence = previous + " " + query
    if any(m[0] not in evidence and m[0] != "一点" for m in _TIME.finditer(reply)):
        flags.add("time")
    for match in _ATTRIBUTED.finditer(reply):
        content = re.sub(r"^(?:那|这)(?:个|片|场|份|件|位|条|本|次|段)?", "", match[1])
        if content and not (_units(content) & _units(evidence)):
            flags.add("attribution")
    if _LISTEN.search(query) and _ADVICE.search(reply):
        flags.add("advice")
    if len(re.findall("[？?]+", reply)) > 1:
        flags.add("question_load")
    if not reply.strip() or reply.rstrip()[-1] not in "。！？.!?…~～」”":
        flags.add("unfinished")
    if _clean(query) and _clean(query) == _clean(reply):
        flags.add("echo")
    if generic_motif(reply):
        flags.add("generic")
    old = set(seen)
    for part in _SPLIT.split(reply[:1024]):
        ids = set(signatures(part))
        if ids & old and _clean(part) not in _clean(query):
            flags.add("repetition")
        old.update(ids)
    return flags


def trim_echo(text, query, seen):
    """Only detach a repeated stock closing when a substantial answer remains."""
    match = re.fullmatch(r"(.{6,}?)([，,。！？!？])\s*([^，,。！？!?\n]{2,16})[。！!？?]?", text, re.S)
    if not match:
        return text
    body, sep, ending = match.groups()
    if (
        generic_motif(_SOFT.sub("", ending))
        and set(signatures(ending)) & set(seen)
        and ending not in query
        and not re.search("但|不过|可以说|只想说|就是|不是|因为|所以", body[-4:])
    ):
        return body + ("。" if sep in "，," else sep)
    return text


def trace(query, reply, flags):
    return {
        "query": key(_clean(query)),
        "length": min(len(reply), 10000),
        "flags": sorted(flags),
        "parts": list(dict.fromkeys(signatures(reply)))[:12],
    }


def valid_traces(traces, moves):
    if not isinstance(traces, dict) or len(traces) > 64:
        return False
    for rid, row in traces.items():
        if (
            rid not in moves
            or not isinstance(row, dict)
            or set(row) != {"query", "length", "flags", "parts"}
            or type(row["length"]) is not int
            or not 0 <= row["length"] <= 10000
            or not isinstance(row["flags"], list)
            or len(row["flags"]) > len(SIGNALS)
            or not all(isinstance(f, str) and f in SIGNALS for f in row["flags"])
            or not isinstance(row["parts"], list)
            or len(row["parts"]) > 12
            or not all(isinstance(h, str) and re.fullmatch("[0-9a-f]{64}", h) for h in [row["query"], *row["parts"]])
        ):
            return False
    return True
