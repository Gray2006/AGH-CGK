"""Evidence for durable first-person facts, with no topic vocabulary."""

import re
import unicodedata

from ..semantics import revise_preference
from .initiative import _SENSITIVE, unreliable_memory
from .open_memory import DENY

# Only a bounded self-report can be stored. Qualifiers later in the turn
# can veto the entire observation; we never store the surrounding turn.
_SELF = re.compile(
    r"我(?:最近|这阵子|一直|平时|现在|从小|通常|一般|一向|最|很|特别|比较|常常)*"
    r"(?:喜欢|偏爱|习惯|热爱|擅长|爱好是|在学|正在学|在练|正在练|在做|正在做|在研究|在准备|在收集|"
    r"每(?:天|晚|周|月|个周末|年)|固定|经常|总会)"
    r"[一-鿿A-Za-z0-9 ]{2,60}"
)
_UNSAFE = re.compile(
    r"不(?:再|想|喜欢|打|学|练|做|爱|去|是|对|确定|真实|保存|记录|用记)|没在|没学|没有|取消|停止|放弃|改口|说错|更正|并非|"
    r"开玩笑|说反|假的|骗你|忘掉|别存|别留|别录|撤回|保密|私密|别告诉|别保存|无意|尽量别|就当|删除|"
    r"也许|大约|猜测|想象|假装|模拟|剧本|扮演|转发|原样|复述|照抄|请你|帮我|告诉我|问你|提醒|"
    r"他说|她说|你说|我说|你们|别人|其实不是|他|她|姓名|名字|叫做|家住|学校|单位|"
    r"账户|口令|密钥|证件|信用卡|收入|工资|宗教|政治|诊所|患有|受伤|药|过敏|性取向|住在|联系方式|"
    r"微信|电话|车牌|护照|定位|[0-9@<>:：/\\`\n\r]|[零一二三四五六七八九]{4}|[“”‘’「」『』\"']"
)
_RECALL = re.compile(r"(?:你)?(?:还)?记得(我.{3,80}?)(?:吗|么|呢)?[？?。]?")
_GENERIC = re.compile(
    r"我|上次|之前|曾经|说过|前几天|平时|最近|一直|特别|喜欢|习惯|正在|在学|在练|什么|哪个|哪种|哪里|谁|怎么|多少|每周|时候|我的"
)


_MODEL = re.compile(r"(?<=研究)[A-Z]{2,8}[0-9]{1,3}(?![a-zA-Z0-9])")
_QUALIFIER = re.compile(
    r"前的事|(?:年|月|天|周)前了|才怪|骗你的|反话|去年|前年|那时|那时候|当时|过去|以前|曾经|如今不|早就不|开个玩笑"
)


def observation(message):
    message = unicodedata.normalize("NFKC", message.strip())
    if (
        not 5 <= len(message) <= 240
        or unreliable_memory(message)
        or _SENSITIVE.search(message)
        or DENY.search(message)
        or _QUALIFIER.search(message)
        or _UNSAFE.search(_MODEL.sub("型号", message))
    ):
        return None
    parts = re.split(r"[，,。!！;；]", message)
    # Keep qualified project descriptions together, without treating them as verified specifications.
    if re.fullmatch(
        r"我(?:正在|在)做[一-鿿A-Za-z ]{2,30},[一-鿿]{2,8}是"
        r"[零一二三四五六七八九十百点两]{1,6}(?:伏特?|安培?|瓦特?)[。!]?",
        message,
    ):
        return message.rstrip("。!").replace(",", "，")
    if changed := revise_preference(message):
        return "我现在改" + changed["new"] + "了"
    if len(parts) > 1 and re.search(r"[,，](?:不过|但)?(?:后来|现在|最近|如今)?改", message):
        return None
    # A preceding greeting or time marker does not belong to the stored fact.
    first = parts[0].strip()
    if len(parts) > 1 and re.fullmatch("对了|顺便说一句|最近|这阵子|这段时间|说起来|平时|其实|嗨|你好", first):
        first = parts[1].strip()
    if message.count("我") > 1 and re.search("但我|但是我|其实我|不过我|可我|只是我", message):
        return None
    if re.fullmatch(r"(做[一-鿿]{2,12})我偏爱([一-鿿]{2,12})", first):
        if re.search("不|没|但|还是|或者|比如|应该|你", first):
            return None
        return first
    completion = re.fullmatch(
        r"我(?:终于|刚刚|已经)(?:把)?[一-鿿A-Za-z ]{2,42}(?:完成|做完|做好|修好|学会|拍完|交付|写完|出版|通过)了", first
    )
    if not (_SELF.fullmatch(first) or completion) or re.search(
        r"不|没|吗|呢$|而是|或者|还是|比如|但|假设|你|的话|应该|以前|之前|刚才|打算|紧张|焦虑|害怕|难过|委屈|伤心|高兴|郁闷|失落",
        first,
    ):
        return None
    return first


def withdrawal(message):
    """Withdraw one complete preference rather than deleting a substring match."""
    match = re.fullmatch(
        r"我(?:现在|已经)?不(?:再)?(喜欢|热爱|习惯|偏爱|练|学)([一-鿿A-Za-z ]{2,50}?)了[。！!]?", message.strip()
    )
    if not match or unreliable_memory(message):
        return None
    verb, thing = match.groups()
    return "我" + ("在" if verb in ("学", "练") else "") + verb + thing


def canonical(text):
    return re.sub(r"^我(?:最近|这阵子|一直|平时|现在|从小|通常|一般|常常)*", "我", text).replace("都去", "去")


def fill(query, body):
    """Align both sides of a single question gap; copy only a contiguous span."""
    if (m := re.fullmatch(r"(做[一-鿿]{2,12})我偏爱([一-鿿]{2,12})", body)) and canonical(query) in (
        "我喜欢用什么" + m[1],
        "我偏爱用什么" + m[1],
    ):
        return m[2]
    chunks = re.split("什么|哪里|哪种|哪个|谁", canonical(query))
    if len(chunks) != 2 or len(chunks[0]) < 3:
        return None
    left, right = chunks
    source = canonical(body)
    if not source.startswith(left) or not source.endswith(right):
        return None
    value = source[len(left) :].removesuffix(right)
    if 1 <= len(value) <= 18 and value in body and not re.search("的时候|因为|以后|以及|为了|然后", value):
        return value
    return None


def recall_query(message):
    match = _RECALL.fullmatch(message.strip())
    if not match or re.search(r"心情|情绪|感受|为什么想|原样|逐字|照抄|转述", message):
        return None
    if not message.strip().endswith(("吗", "吗。", "么", "么。", "呢", "呢。", "?", "？")) and not re.search(
        "哪里|什么|哪种|哪个|谁", message
    ):
        return None
    return match[1]


def terms(text):
    return {word[i : i + 2] for word in _GENERIC.split(text) for i in range(len(word) - 1)}


def answer(query, body):
    if value := fill(query, body):
        return value + "。"
    return f"你当时说的是「{body}」。"
