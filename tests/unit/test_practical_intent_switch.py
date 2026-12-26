"""Current concrete requests should override old listening-only instructions."""

import pytest
from test_dialogue_generation_policy import make

from agh_cgk.user_relation.adaptation import mode_for
from agh_cgk.user_relation.emotion import infer_appraisal


@pytest.mark.parametrize(
    "query",
    (
        "但现在给我一个具体的道歉方法。",
        "我明天要演讲，有点紧张，但现在给我一个准备方法。",
        "刚才只想吐槽，但是现在给我一个解决方案。",
        "给我三个练习步骤。",
        "不用担心，给我一个方法。",
    ),
)
def test_concrete_help_without_question(query):
    assert mode_for(query, infer_appraisal(query)) == "help"


@pytest.mark.parametrize("query", ("我不要你给我方法。", "我只是想聊聊，不想要建议。", "别给我具体方案。"))
def test_concrete_help_not_inferred_from_decline(query):
    assert mode_for(query, infer_appraisal(query)) == "listen"


def test_current_practical_request_gets_actual_help_and_guarded_sampling():
    chat = make("先听你说。", "先承认刚才的语气不妥，再诚恳道歉。", focused_context=True)
    chat.converse(user_message="我只是想说说，不要给我建议。", learn_unknown=False)
    result = chat.converse(user_message="但现在给我一个具体的道歉方法。", learn_unknown=False)
    call = chat.ctx.llm.calls[-1]
    assert "你提供实际帮助" in call["system"]
    assert result["generation_control"]["initial"]["reason"] == "guarded"
    assert result["generation_control"]["initial"]["forwarded"] == 0.1
    assert len(chat.ctx.llm.calls) == 2
