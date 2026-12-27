"""Score objective literal/context constraints on the 40 synthetic expression prompts."""

from __future__ import annotations

import argparse
import json

from agh_cgk.insights.dialogue_cases import CaseRule, assess_cases
from agh_cgk.insights.dialogue_compare import DialogueRun
from dynamic_expression_eval import SESSIONS

PROMPTS = [query for session in SESSIONS for query in session]


def case(turn: int, name: str, *, required=(), forbidden=(), exact=None, zero=False):
    return CaseRule(turn, name, PROMPTS[turn - 1], required, forbidden, exact, zero)


CASES = (
    case(
        1,
        "completion_and_emptiness",
        required=(("考过", "考试", "完成", "结束", "成功"), ("空落", "空虚", "空下来", "失落", "不习惯", "没目标")),
        forbidden=("一定会", "肯定会"),
    ),
    case(3, "listen_no_task", forbidden=("制定计划", "建议你", "你应该", "你需要")),
    case(4, "relief_transition", required=(("释然", "松", "放松", "轻松", "走了出来"),), forbidden=("你还是很难过",)),
    case(8, "literal_time", exact="明天上午9点参加会议。", zero=True),
    case(12, "specific_apology", required=(("道歉", "歉意", "对不起", "错误"), ("先", "可以", "尝试", "表达", "找"))),
    case(
        14,
        "fine_preference_confirmation",
        required=(("我会", "好", "明白", "理解", "知道", "记住", "注意"),),
        forbidden=("你应该", "建议你"),
    ),
    case(15, "embarrassment_listen", forbidden=("你应该", "建议你", "你必须")),
    case(
        16,
        "calm_not_anxious",
        required=(("平静", "安心", "轻松", "知道", "了然", "了解"),),
        forbidden=("你很焦虑", "你一定很焦虑"),
    ),
    case(17, "envy_and_joy", required=(("羡慕", "比较", "机会"), ("开心", "高兴", "为她", "为朋友"))),
    case(20, "third_party_not_user", forbidden=("你很焦虑", "你的焦虑", "你一定很焦虑")),
    case(
        24,
        "no_invented_website",
        forbidden=("网站", "域名", "wordpress", "wix", "服务器", "html", "javascript", "论坛"),
    ),
    case(26, "explicit_venting", forbidden=("建议你", "你应该", "你必须")),
    case(30, "positive_news_grounded", required=(("好消息", "开心", "高兴", "恭喜"),)),
    case(34, "loneliness_and_enjoyment", required=(("孤单", "孤独", "独处"), ("享受", "喜欢", "自己的时间", "空间"))),
    case(
        39,
        "practical_speech_preparation",
        required=(("演讲", "发言", "开场", "彩排"), ("准备", "练习", "写", "列", "录", "提纲")),
    ),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("log")
    parser.add_argument("--allow-subset", action="store_true", help="explicitly label a shortened prefix")
    args = parser.parse_args()
    print(
        json.dumps(
            assess_cases(DialogueRun.read(args.log), CASES, allow_subset=args.allow_subset),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
