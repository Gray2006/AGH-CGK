from agh_cgk.cognitive.dialogue import DialogueFrame
from agh_cgk.cognitive.output_review import review_without_generation


def test_detachable_exact_repeat_no_model():
    frame = DialogueFrame("reply", "assistant", "user")
    raw = "终于可以安心休息一下了，终于可以安心休息一下了。"
    result = review_without_generation("我完成了任务。", raw, frame, authorized=True)
    assert result.text == "终于可以安心休息一下了。"
    assert result.repairs == ("exact_repeat",) and result.model_calls == 0
    assert review_without_generation("请原样重复", raw, frame, authorized=True).text == raw


def test_protected_code_and_literal_contract():
    frame = DialogueFrame("draft", "user", "colleague", expected_phrases=("具体日期",))
    raw = "大家好，欢迎来到例会。今天我们将讨论具体日期。"
    result = review_without_generation("不要虚构议程", raw, frame, authorized=True, no_agenda_supplied=True)
    assert result.text == raw and result.withheld  # must not silently delete an explicitly required literal
    assert review_without_generation("请核对", raw, frame, authorized=True, protected=True).text == raw


def test_actual_pilot_agenda_failure_regression():
    raw = "大家好，欢迎来到我们的例会。今天的会议将围绕我们最近的项目进展展开。"
    frame = DialogueFrame("draft", "user", "colleagues")
    reviewed = review_without_generation(
        "帮我写一句例会开场白，但我不知道议程，不能编造具体议程。", raw, frame, authorized=True, no_agenda_supplied=True
    )
    assert reviewed.text == "大家好，欢迎来到我们的例会。"
    assert reviewed.repairs == ("unsupported_agenda",)


def test_review_context_and_opt_in_critical_gate():
    import pytest

    frame = DialogueFrame("reply", "assistant", "user")
    raw = "你上次提过朋友送了纸鹤，那份礼物真温暖。"
    query = "今天想起它了。"
    without = review_without_generation(query, raw, frame, authorized=True, critical_gate=True)
    with_evidence = review_without_generation(
        query, raw, frame, authorized=True, critical_gate=True, previous_user_text="朋友送了纸鹤。"
    )
    assert "attribution" in without.after_flags and without.withheld
    assert "attribution" not in with_evidence.after_flags and not with_evidence.withheld
    assert not review_without_generation(query, raw, frame, authorized=True).withheld
    protected = review_without_generation("原样引用", raw, frame, authorized=True, protected=True, critical_gate=True)
    assert protected.text == raw and not protected.withheld
    with pytest.raises(PermissionError):
        review_without_generation(query, raw, frame, authorized=True, previous_user_text="a" * 4097)


def test_direct_draft_actual_role_reversal_regression():
    from agh_cgk.cognitive.dialogue import check_draft_contract

    frame = DialogueFrame("draft", "user", "organizer", direct_draft=True)
    raw = "请主办方知道你因故无法赴约。"
    query = "以我的身份给主办方说临时无法赴约，理由不要编。"
    assert check_draft_contract(frame, raw, authorized=True)["meta_role"]
    result = review_without_generation(query, raw, frame, authorized=True)
    assert result.withheld and result.text == raw and result.model_calls == 0
    for actual in ("很抱歉，临时无法赴约。", "您好，我临时无法赴约，感谢您的理解。"):
        assert check_draft_contract(frame, actual, authorized=True)["eligible"]
    normal = DialogueFrame("draft", "user", "organizer")
    assert check_draft_contract(normal, raw, authorized=True)["eligible"]
