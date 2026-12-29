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
# Detect only strong causal/ability claims, not every tentative reflection.
_ASSERTION = re.compile(
    r"(?<![不没能难])(?:肯定(?:是因为|是|会|很|有|不|让|在|已经|没)|一定是因为|一定是|显然是|"
    r"说明你|足以证明你|证明了你|看得出(?:来)?你|这就意味着你)([^，,。！？?!；;\n]{1,48})"
)
# Only a few movable intensifiers are safe to remove within a clause.
_MODIFIER = re.compile(
    r"(?<=[一-鿿])(?<![不没非是准精])(确实|的确)(?=很|是|会|让|比|太|不|有|能|对|挺|更|好|需要|容易|难|值得|喜欢|令人|可以|特别|像)"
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
SIGNALS = frozenset(
    ("time", "attribution", "inference", "repetition", "advice", "question_load", "echo", "unfinished", "generic")
)
CRITICAL = frozenset(("time", "attribution", "inference", "advice"))
GUIDE = (
    "先抓住这次话里有依据的一点。没说的时间、地点、经历不要补全，也别假装曾听过。接住这次的感受，省去惯用的安慰结尾。"
)


def eligible(query):
    return bool(re.search("[一-鿿]", query) and not _EXCLUDE.search(query))


def _clean(text):
    return re.sub(r"\W+", "", text).casefold()


def _units(text):
    return {text[i : i + 2] for i in range(len(text) - 1)}


_ACTOR = re.compile(r"爸妈|父母|家人|同事|教练|队友|老师|室友|老板|领导")
_REACTION = re.compile(r"一定|肯定|抱住|拥抱|鼓掌|欢呼|哭了|落泪|激动|骄傲|高兴|开心")
_BURDEN = re.compile(r"(?:听起来|感觉|看来|能感觉到).{0,18}(?:不容易|承受了不少|辛苦|压力)")


def signatures(text):
    """Short clause and stock-family fingerprints, never raw text."""
    for part in _SPLIT.split(text[:1024]):
        if _BURDEN.search(part):
            yield key("act:burden")
        for match in _MODIFIER.finditer(part):
            yield key("modifier:" + match[0])
        clean = _SOFT.sub("", _clean(part))
        if 3 <= len(clean) <= 22:
            yield key(clean)
        if motif := generic_motif(clean):
            yield key("motif:" + motif)


def recent(traces):
    return set(chain.from_iterable(row["parts"] for row in list(traces.values())[-5:]))


# Require a local predicate as well as a number or actor. A duration from an
# unrelated action, or a spectator who was merely present, is not evidence.
_AMOUNT = re.compile(r"(?:半|[一二两三四五六七八九十百零0-9]{1,4})(?:个月|小时|年|周|天|晚|次|遍|版|轮)")
_ACTION = re.compile(r"准备|备战|训练|练习|坚持|等待|等|修改|改|重写|熬夜|熬|奔波|花|用时|加班|排练|参加|跑")
_WITNESS = re.compile(r"观众|路人|同学|同伴|粉丝|裁判|评委|亲友|朋友|邻居|家属|家人|同事|队友|教练|老师|爸妈|父母")
_EVENT = re.compile(r"喊|叫着|挥手|鼓掌|欢呼|拥抱|抱住|哭了|落泪|加油|送花|拍照|举牌|围住|庆祝|起立")
_NONFACT = re.compile(r"^(?:如果|假如|要是|建议|不妨|可以|你可以|下次|不如|试试)|(?:可以|不妨|建议你)")
_NEGATED = re.compile(r"没|并非|不是|从未|如果|假如|要是|未曾")


def detail_checks(query, reply, previous=""):
    """Return (claim type, support) only. Do not retain text or infer evidence from a reply."""
    evidence = [s for text in (previous, query) for s in re.split(r"[。！？?!；;，,]", text) if not _NEGATED.search(s)]
    for clause in re.split(r"[。！？?!；;，,]", reply[:2048]):
        clause = clause.strip()
        if _NONFACT.search(clause) or _NEGATED.search(clause):
            continue
        actor = _WITNESS.search(clause)
        event = _EVENT.search(clause)
        if actor and event:
            yield "inference", any(actor[0] in s and event[0] in s for s in evidence)
        for amount in _AMOUNT.finditer(clause):
            action = list(_ACTION.finditer(clause[: amount.start()]))
            if not action:
                continue
            verb = action[-1][0]
            yield "time", any(verb in s and any(n[0] == amount[0] for n in _AMOUNT.finditer(s)) for s in evidence)


def issues(query, reply, seen=(), previous=""):
    flags = {kind for kind, supported in detail_checks(query, reply, previous) if not supported}
    evidence = previous + " " + query
    if any(m[0] not in evidence and m[0] != "一点" for m in _TIME.finditer(reply)):
        flags.add("time")
    for clause in re.split("[。！？!?]", reply):
        if (
            _REACTION.search(clause)
            and not re.search("如果|假如|要是", clause)
            and any(actor not in evidence for actor in _ACTOR.findall(clause))
        ):
            flags.add("inference")
    for match in _ATTRIBUTED.finditer(reply):
        content = re.sub(r"^(?:那|这)(?:个|片|场|份|件|位|条|本|次|段)?", "", match[1])
        if content and not (_units(content) & _units(evidence)):
            flags.add("attribution")
    for match in _ASSERTION.finditer(reply):
        claim = match[1].rstrip("吧啊呢呀嘛了")
        if claim and claim not in evidence and match[0] not in evidence:
            flags.add("inference")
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
    """Remove repeated detachable modifiers and complete stock endings only."""
    prior = set(seen)

    def omit(match):
        digest = key("modifier:" + match[0])
        if digest in prior and match[0] not in query:
            return ""
        prior.add(digest)
        return match[0]

    if not re.search(r"""[“”「」"'`]""", text):
        text = _MODIFIER.sub(omit, text)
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
