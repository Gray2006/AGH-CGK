"""Planning and advice diagnostics use the same last explicit intent boundary."""

import pytest
from test_dynamic_expression import make

from agh_cgk.user_relation.adaptation import mode_for
from agh_cgk.user_relation.emotion import infer_appraisal
from agh_cgk.user_relation.expression import listening_only
from agh_cgk.user_relation.intent import (
    explicit_dialogue_intent,
    general_help,
    listening_switch,
    practical_switch,
    prior_user_context,
)


@pytest.mark.parametrize(
    "query",
    (
        "先听我说，后来给个具体道歉方法。",
        "先听我说，不过提供一个实际步骤。",
        "先听我说，不过我现在想要你提供方法。",
        "先听我说，不要给我建议，现在给我方法。",
        "先听我说，不要给我建议现在给我方法。",
        "我只想吐槽，给个实际方案吧。",
        "别只听，给我个办法。",
        "我不想要建议，而是给我一个操作步骤。",
    ),
)
def test_later_affirmative_help_wins_in_both_paths(query):
    assert explicit_dialogue_intent(query) == "help"
    assert mode_for(query, infer_appraisal(query)) == "help"
    assert not listening_only(query)


@pytest.mark.parametrize(
    "query",
    (
        "我不要你给我方法。",
        "我只是想聊聊，不想给我建议。",
        "先听我说，他说“给我个方法”。",
        "先听我说，别再给我任何方法。",
        "先给我建议，后来只想吐槽。",
        "我只想吐槽为什么会这样。",
        "先听我说，不想你帮我解决。",
        "先听我说，后面不需要你提供方法。",
    ),
)
def test_negation_quote_or_later_listening_wins(query):
    assert explicit_dialogue_intent(query) == "listen"
    assert mode_for(query, infer_appraisal(query)) == "listen"
    assert listening_only(query)


def test_general_question_not_mistaken_for_listen_or_lost_on_punctuation():
    assert explicit_dialogue_intent("我想聊聊为什么会这样。") is None
    assert general_help("我想聊聊为什么会这样。")
    assert mode_for("为什么会这样？", infer_appraisal("为什么会这样？")) == "help"
    assert not general_help("他引用了“为什么会这样”。")
    assert not listening_only("告诉我为什么？")


def test_real_reply_path_not_given_conflicting_advice_warning_or_extra_call():
    chat = make("先写出你要承认的那件事，再真诚道歉。", focused_context=True)
    output = chat.converse(user_message="先听我说，不过提供一个实际道歉步骤。", learn_unknown=False)
    assert len(chat.ctx.llm.calls) == 1
    assert "别给建议" not in chat.ctx.llm.calls[-1]["system"]
    assert "能验证的下一步" in chat.ctx.llm.calls[-1]["system"]
    assert "unsolicited_advice" not in output["expression_warnings"]


def test_practical_switch_skips_prior_assistant_listening_answer():
    chat = make("先听你说。", "先承认刚才说话太重，再道歉。", focused_context=True)
    chat.converse(user_message="我对朋友说了很重的话，有点后悔，只想吐槽。", learn_unknown=False)
    chat.converse(user_message="先听我说，不过提供一个实际道歉步骤。", learn_unknown=False)
    last = chat.ctx.llm.calls[-1]
    assert "用户已改为求助" in last["system"]
    assert "先听你说" not in last["prompt"]
    assert "我对朋友说了很重的话" in last["prompt"]
    assert len(chat.ctx.llm.calls) == 2
    assert practical_switch("给我一个方法。", "先听我说。")
    assert not practical_switch("先听我说，他说‘给我方法’。")


def test_listening_switch_drops_preceding_task_and_draft_without_extra_call():
    chat = make("先列出道歉的两个步骤。", "好，你慢慢说。", focused_context=True)
    chat.converse(user_message="给我一个道歉方法。", learn_unknown=False)
    chat.converse(user_message="不用给方案，先听我说。", learn_unknown=False)
    last = chat.ctx.llm.calls[-1]
    assert "停止上一轮建议或任务" in last["system"]
    assert "先列出道歉" not in last["prompt"]
    assert "给我一个道歉方法" not in last["prompt"]
    assert len(chat.ctx.llm.calls) == 2
    assert listening_switch("先听我说。", "给我一个方法。")
    assert not listening_switch("先听我说，不过给我一个方法。")


def test_previous_context_omits_only_standalone_listening_controls():
    assert prior_user_context("先听我说。") == ""
    assert prior_user_context("我不要你给我方法。") == ""
    assert prior_user_context("我对朋友说了很重的话，有点后悔，只想吐槽。") == "我对朋友说了很重的话，有点后悔，"
    assert prior_user_context("先听我说，他说“给我个方法”。") == "他说“给我个方法”。"
    assert prior_user_context("我昨天考试没过只想吐槽。") == "我昨天考试没过只想吐槽。"


def test_previous_context_preserves_quoted_punctuation_and_control_words():
    text = "先听我说，他说‘开始吧，先听我说，别给建议。’。"
    assert prior_user_context(text) == "他说‘开始吧，先听我说，别给建议。’。"
