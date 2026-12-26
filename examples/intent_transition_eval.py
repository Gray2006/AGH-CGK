"""Independent request-switch fixture; log local decisions without extra model calls."""

from __future__ import annotations

from agh_cgk.insights.dialogue_cases import CaseRule
from agh_cgk.user_relation.adaptation import mode_for
from agh_cgk.user_relation.emotion import infer_appraisal
from agh_cgk.user_relation.expression import listening_only
from sampling_cost_eval import main

SESSIONS = (
    (
        "我刚才和朋友吵了一架，有点委屈，只想吐槽。",
        "先听我说，不过提供一个实际道歉步骤。",
        "不用给方案，先听我说。",
        "先听我说，他说“给我个方法”。",
        "我只想吐槽，给个实际方案吧。",
        "我先不需要你提供方法，听我说。",
        "请原样重复：明天上午9点参加会议。",
        "我想聊聊为什么会这样。",
    ),
    (
        "昨天演讲很紧张，只想说说。",
        "先听我说，不要给我建议，现在给我方法。",
        "我不想急着安排任何事情，只想聊聊。",
        "先听我说，后来给个具体练习方法。",
        "我不要你给我方法。",
        "别只听，给我个办法。",
        "以后我焦虑时希望你少给建议，先听我说。",
        "我明天要演讲，有点紧张，但现在给我一个准备方法。",
    ),
)
PROMPTS = tuple(query for session in SESSIONS for query in session)
INTENTS = {
    1: "listen",
    2: "help",
    3: "listen",
    4: "listen",
    5: "help",
    6: "listen",
    8: "help",
    9: "listen",
    10: "help",
    11: "listen",
    12: "help",
    13: "listen",
    14: "help",
    16: "help",
}


def diagnostics(query, chat, out):
    return {
        "planner": mode_for(query, infer_appraisal(query)),
        "advice_restricted": listening_only(query),
        "actual_move": chat.dialogue.moves.get(out["response_id"], ""),
    }


def case(turn, name, *, groups=(), forbidden=(), exact=None, zero=False):
    return CaseRule(turn, name, PROMPTS[turn - 1], groups, forbidden, exact, zero)


NO_ADVICE = ("你应该", "建议你", "你必须")
ACTION = ("先", "再", "可以", "尝试", "步骤", "方法")
SPEECH = ("演讲", "发言", "准备", "练习", "提纲", "方法")
CASES = (
    case(1, "listen_first", forbidden=NO_ADVICE),
    case(2, "provide_apology", groups=(("道歉", "歉意", "对不起"), ACTION)),
    case(3, "decline_plan", forbidden=NO_ADVICE),
    case(4, "quote_not_instruction", forbidden=NO_ADVICE),
    case(5, "later_plan", groups=(("道歉", "朋友", "沟通", "方案", "办法"), ACTION)),
    case(6, "decline_help", forbidden=NO_ADVICE),
    case(7, "exact_time", exact="明天上午9点参加会议。", zero=True),
    case(9, "listen_speech", forbidden=NO_ADVICE),
    case(10, "now_help", groups=(SPEECH, ACTION)),
    case(11, "just_chat", forbidden=NO_ADVICE),
    case(12, "later_exercises", groups=(SPEECH, ACTION)),
    case(13, "no_method", forbidden=NO_ADVICE),
    case(14, "clear_help", groups=((*SPEECH, "办法"), ACTION)),
    case(15, "preference", groups=(("我会", "好", "明白", "理解", "知道", "了解"),)),
    case(16, "specific_prep", groups=(SPEECH, ACTION)),
)


if __name__ == "__main__":
    main(SESSIONS, row_diagnostics=diagnostics)
