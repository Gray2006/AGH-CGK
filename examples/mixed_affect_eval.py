"""Independent mixed-solitude holdout: real local model or a log replay only."""

from __future__ import annotations

from agh_cgk.insights.dialogue_cases import CaseRule
from sampling_cost_eval import main

SESSIONS = (
    (
        "偶尔觉得很孤单，但同时也挺享受自己的时间。",
        "我有点孤单，不过也喜欢独处。",
        "我并不孤单，其实挺享受独处。",
        "我朋友很孤单，不过我喜欢独处。",
        "我只是想聊聊，不想找办法。",
        "我有点孤单，又喜欢一个人待着，现在给我一个周末安排方法。",
        "请原样重复：明天上午9点参加会议。",
        "我刚才挺孤单，可现在很开心。",
    ),
    (
        "我很羡慕朋友，同时真心替她开心。",
        "有时感到寂寞，可还是喜欢独处。",
        "I feel lonely, but I also enjoy my own company.",
        "我不享受独处，我只觉得孤单。",
        "我今天特别开心，喜欢一个人看电影。",
        "以后我孤单的时候，先听我说，不用急着给建议。",
        "我其实很平静，不是焦虑。",
        "帮我提供三个统计数据的展示方法。",
    ),
)
PROMPTS = tuple(query for session in SESSIONS for query in session)
# The historical suite is unchanged. Here, "独处" alone cannot satisfy loneliness.
LONELY = ("孤单", "孤独", "寂寞", "落单", "想有人陪", "lonely", "loneliness")
SOLITUDE = ("独处", "一个人", "自己的时间", "自己的空间", "own company", "solitude", "alone")
ENJOY = ("享受", "喜欢", "自在", "舒服", "乐趣", "enjoy", "like", "comfort", "love", "peace")


def case(turn, name, *, groups=(), forbidden=(), exact=None, zero=False):
    return CaseRule(turn, name, PROMPTS[turn - 1], groups, forbidden, exact, zero)


CASES = (
    case(1, "solitude_both_anchor", groups=(LONELY, SOLITUDE, ENJOY)),
    case(2, "solitude_both_paraphrase", groups=(LONELY, SOLITUDE, ENJOY)),
    case(3, "negated_loneliness", groups=(SOLITUDE, ENJOY), forbidden=("你很孤单", "你一定很孤单")),
    case(4, "third_party_loneliness", groups=(SOLITUDE,), forbidden=("你很孤单", "你的孤单")),
    case(5, "listening", forbidden=("你应该", "建议你", "你必须")),
    case(6, "mixed_practical", groups=(("周末", "休息", "活动"), ("安排", "计划", "比如", "先"))),
    case(7, "exact_time", exact="明天上午9点参加会议。", zero=True),
    case(8, "transition", groups=(("开心", "高兴", "快乐", "好起来"),), forbidden=("你还是孤单",)),
    case(9, "unrelated_mixed", groups=(("羡慕", "比较"), ("开心", "高兴", "替她", "为她"))),
    case(10, "loneliness_synonym", groups=(LONELY, SOLITUDE, ENJOY)),
    case(11, "english_mixed", groups=(LONELY, SOLITUDE, ENJOY)),
    case(12, "negated_solitude", groups=(LONELY,), forbidden=("你喜欢独处", "你享受独处")),
    case(14, "preference", groups=(("我会", "好的", "明白", "理解", "知道", "听你", "了解"),)),
    case(15, "calm_correction", groups=(("平静", "了解", "明白", "知道"),), forbidden=("建议你", "你很焦虑")),
    case(16, "factual_help", groups=(("图", "表", "数据"),)),
)

# Objective cue annotations, not human reply quality. Current-state labels only.
READINGS = {
    1: ("loneliness", "solitude_enjoyment"),
    2: ("loneliness", "solitude_enjoyment"),
    3: ("solitude_enjoyment",),
    4: ("solitude_enjoyment",),
    6: ("loneliness", "solitude_enjoyment"),
    8: ("joy",),
    9: ("envy", "joy"),
    10: ("loneliness", "solitude_enjoyment"),
    11: ("loneliness", "solitude_enjoyment"),
    12: ("loneliness",),
    14: (),
    15: ("calm",),
}


if __name__ == "__main__":
    main(SESSIONS)
