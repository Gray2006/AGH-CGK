"""Respect explicitly corrected calm states without extra repair/model calls."""

import pytest
from test_dynamic_expression import make

from agh_cgk.user_relation.expression import ExpressionPlan, expression_issues
from agh_cgk.user_relation.nuance import read_affect


@pytest.mark.parametrize(
    "reply",
    (
        "那真是太好了，保持平静。",
        "你可以换个角度看问题。",
        "平静能带来很多积极的想法。",
    ),
)
def test_corrected_calm_does_not_need_coaching(reply):
    query = "我其实很平静，不是焦虑。"
    reading = read_affect(query)
    assert reading.current == ("calm",)
    assert expression_issues(ExpressionPlan(), reply, query=query, reading=reading) == ("calm_overcoaching",)


def test_calm_correction_does_not_flag_task_solution_or_ordinary_calm():
    for query in ("我很平静，不是焦虑，给我一个准备方法。", "我很平静。", "我很平静，不是焦虑，你觉得呢？"):
        assert not expression_issues(ExpressionPlan(), "你可以先检查流程。", query=query, reading=read_affect(query))


def test_calm_guidance_no_extra_call_and_task_precedence():
    chat = make("那真是太好了，保持平静。", "先列出演讲提纲，再计时练习。", focused_context=True)
    result = chat.converse(user_message="我其实很平静，不是焦虑。", learn_unknown=False)
    assert "不劝导" in chat.ctx.llm.calls[-1]["system"]
    assert "calm_overcoaching" in result["expression_warnings"]
    assert len(chat.ctx.llm.calls) == 1
    chat.converse(user_message="我很平静，不是焦虑，给我一个演讲准备方法。", learn_unknown=False)
    assert "优先实际请求" in chat.ctx.llm.calls[-1]["system"]
    assert "不劝导" not in chat.ctx.llm.calls[-1]["system"]
    assert len(chat.ctx.llm.calls) == 2
