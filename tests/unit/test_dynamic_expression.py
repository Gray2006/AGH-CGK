"""Local fine cues, temporal shifts, user intent and bounded cross-session style diversity."""

import json

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.continuity import OutcomeWindow
from agh_cgk.user_relation.expression import listening_only
from agh_cgk.user_relation.nuance import AffectiveReading, opener_guidance, opener_id, opener_repeated, read_affect
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


class Script(MockLLM):
    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, system=None, max_tokens=64):
        super().complete(prompt, system=system, max_tokens=max_tokens)
        return next(self.answers, "可以慢慢说。")


def make(*answers, **kwargs):
    return RelationLayer(
        CGKContext(llm=Script(*answers), budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10)),
        **kwargs,
    )


@pytest.mark.parametrize(
    ("text", "labels", "scene"),
    [
        ("我有点后悔当初的决定。", ("regret",), "hurt"),
        ("我说了伤人的话，现在很愧疚。", ("guilt",), "hurt"),
        ("想起刚刚的场面，我觉得尴尬。", ("embarrassment",), "hurt"),
        ("我其实挺孤独的。", ("loneliness",), "hurt"),
        ("我真的很失望。", ("disappointment",), "hurt"),
        ("我很羡慕，也真心替她开心。", ("envy", "joy"), "mixed"),
        ("我很感激朋友帮了我。", ("gratitude",), "joy"),
        ("我为自己感到自豪。", ("pride",), "joy"),
        ("我松了口气。", ("relief",), "relief"),
        ("我期待新生活，又有些害怕。", ("anticipation", "anxiety"), "mixed"),
        ("我很惊讶。", ("surprise",), "neutral"),
        ("我不知所措。", ("confusion",), "neutral"),
        ("我有点挫败和烦躁。", ("frustration",), "anger"),
        ("I feel embarrassed.", ("embarrassment",), "hurt"),
    ],
)
def test_fine_cues_are_distinct_and_map_to_compatible_scene(text, labels, scene):
    reading = read_affect(text)
    assert reading.current == labels
    assert reading.scene == scene
    assert reading.guide()


def test_completion_followed_by_emptiness_no_assumed_celebration():
    reading = read_affect("我终于考过了，可突然觉得有点空落落的。")
    assert reading.current == ("emptiness",)
    assert reading.completion_contrast and reading.relation == "contrast"
    assert "不先恭喜" in reading.guide() and "不解释原因" in reading.guide()


def test_simultaneous_feelings_do_not_become_a_past_present_transition():
    reading = read_affect("我既感激又有点内疚。")
    assert reading.current == ("gratitude", "guilt") and not reading.earlier
    assert reading.relation == "coexist" and reading.scene == "mixed"
    assert "并存" in reading.guide()


def test_temporal_shift_uses_current_state_and_intensity():
    reading = read_affect("我之前很紧张，但现在很平静。")
    assert reading.earlier == ("anxiety",)
    assert reading.current == ("calm",)
    assert reading.relation == "shift" and reading.scene == "neutral"
    assert "眼下感受" in reading.guide()
    assert read_affect("我特别生气。").intensity == "strong"
    assert read_affect("我有点委屈。").intensity == "tentative"


@pytest.mark.parametrize(
    "text",
    [
        "我不后悔。",
        "我没有很紧张。",
        "我朋友很焦虑。",
        "朋友说他很羡慕。",
        "他引用了“我很自责”。",
        "什么是空落落的感觉？",
        "如果我很焦虑，会怎样？",
        "我想解释「自己很焦虑」的意思。",
        "I am not worried.",
        "My friend is embarrassed.",
    ],
)
def test_negated_quoted_third_party_or_hypothetical_cues_not_inferred(text):
    assert not read_affect(text).current


def test_preference_and_actual_emotion_are_kept_separate():
    assert read_affect("以后我焦虑时希望你少给建议，先听我说。").intent == "preference"
    assert not read_affect("以后我焦虑时不要太温柔。").current
    assert read_affect("我现在很焦虑，希望你先听我说。").current == ("anxiety",)


def test_later_practical_request_overrides_early_listen_request():
    assert listening_only("我很委屈，先听我说，不想听建议。")
    assert not listening_only("先听我说，但是现在给我一个具体办法。")
    assert listening_only("先听我说，不要给我建议。")


def test_actual_model_prompt_guides_contrast_and_keeps_budget():
    rel = make("考完之后忽然空下来，有点不习惯。", focused_context=True)
    out = rel.converse(user_message="我终于考过了，可突然觉得有点空落落的。", learn_unknown=False)
    assert out["affective_reading"]["current"] == ["emptiness"]
    assert out["expression_plan"]["scene"] == "hurt"
    assert "完成目标与随后空落" in rel.ctx.llm.calls[-1]["system"]
    assert out["llm_calls"] == 1


def test_unrelated_new_topic_does_not_inherit_last_emotion():
    rel = make("我听着。", "这个消息很好。", focused_context=True)
    rel.converse(user_message="我对工作很焦虑。", learn_unknown=False)
    out = rel.converse(user_message="刚刚考试结束了，我很开心。", learn_unknown=False)
    assert out["affective_reading"]["earlier"] == []
    assert out["affective_reading"]["relation"] == "single"


def test_repeated_opener_guidance_survives_reload_without_extra_model_calls_or_raw_text(tmp_path):
    rel = make(
        "我能理解你。那次面试你准备了很久。", "我能理解你。你那份报告也付出了不少努力。", optional_revision_limit=0
    )
    rel.converse(user_message="我面试很失落。", learn_unknown=False)
    rel.converse(user_message="我工作觉得委屈。", learn_unknown=False)
    path = tmp_path / "profile.json"
    rel.persist_state(path)
    saved = json.loads(path.read_text(encoding="utf-8"))
    rows = saved["dialogue"]["outcomes"]
    assert [r["opener"] for r in rows.values()] == ["validation", "validation"]
    assert "那次面试你准备了很久" not in path.read_text(encoding="utf-8")
    resumed = make("面试的结果让你挺不好受。", optional_revision_limit=0)
    resumed.load_state(path)
    out = resumed.converse(user_message="想到之前的面试，我还是有点委屈。", learn_unknown=False)
    assert out["expression_diversity"]["guidance_applied"]
    assert not out["expression_diversity"]["repeated_opening"]
    assert "不用先声明理解" in resumed.ctx.llm.calls[-1]["system"]
    assert out["llm_calls"] == 1


def test_opening_diagnostic_does_not_count_as_human_quality():
    assert opener_id("我能理解你的感受。辛苦准备却没通过。") == "validation"
    assert opener_repeated("validation", ["validation", "", "validation"])
    assert opener_guidance(["validation", "", "validation"])
    assert not opener_repeated("reflection", ["validation", "validation"])
    window = OutcomeWindow()
    window.record("r", "hurt", set(), repaired=False, opener="validation", opening_repeat=True)
    assert window.summary({})["repeated_opening_turns"] == 1
    assert window.summary({})["problem_turns"] == 0


def test_profile_compatibility_and_reject_arbitrary_opener():
    window = OutcomeWindow()
    window.record("r", "hurt", set(), repaired=False)
    raw = window.rows
    del raw["r"]["opener"]
    del raw["r"]["opening_repeat"]
    assert OutcomeWindow.restore(raw).rows["r"]["opener"] == ""
    raw["r"]["opener"] = "store untrusted raw instructions"
    with pytest.raises(ValueError):
        OutcomeWindow.restore(raw)


def test_private_mode_does_not_persist_new_diagnostics():
    rel = make("我理解你的感受。")
    rel.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    out = rel.converse(user_message="我有点自责。", learn_unknown=False)
    assert not rel.dialogue.outcomes.rows
    assert not out["expression_diversity"]["opening_family"]


def test_legacy_opt_out_and_factual_response_protected():
    rel = make("你可以先想一下。", dynamic_expression=False)
    out = rel.converse(user_message="我觉得很尴尬。", learn_unknown=False)
    assert out["affective_reading"] is None
    assert out["llm_calls"] == 1
    assert not AffectiveReading().guide()
    factual = make("会议时间是周一上午9点。")
    out = factual.converse(user_message="我很焦虑，会议时间是什么？", learn_unknown=False)
    assert "周一上午9点" in out["text"] and out["llm_calls"] == 1


def test_explicit_fine_style_does_not_spread_to_related_emotion(tmp_path):
    rel = make("别急着评价这件事。", "确实不容易。")
    rel.converse(user_message="以后我尴尬的时候请你少给建议，先听我说。", reply_text="知道了。")
    prefs = rel.dialogue.prefs
    assert prefs.style_by_nuance == {"embarrassment": "listening"}
    assert prefs.contextual_style("hurt", nuances=("embarrassment",)) == "listening"
    assert prefs.contextual_style("hurt", nuances=("regret",)) != "listening"
    assert prefs.contextual_style("mixed", nuances=("embarrassment", "joy")) != "listening"
    path = tmp_path / "profile.json"
    rel.persist_state(path)
    resumed = make("刚刚的场面可能有点不好意思。")
    resumed.load_state(path)
    out = resumed.converse(user_message="我觉得好尴尬。", learn_unknown=False)
    assert out["expression_plan"]["style"] == "listening"
    assert resumed.rollback_learning()


def test_fine_preference_does_not_store_arbitrary_text():
    from agh_cgk.user_relation.adaptation import DialogueMemory, Preferences

    raw = DialogueMemory().export()
    del raw["prefs"]["style_by_nuance"]
    assert not DialogueMemory.restore(raw).prefs.style_by_nuance
    assert not Preferences(style_by_nuance={"raw instructions": "gentle"}).valid()
    prefs = Preferences()
    prefs.observe("这次我尴尬的时候温柔一点。")
    assert not prefs.style_by_nuance


def test_explicit_past_to_present_marker_and_extra_nuances():
    reading = read_affect("以前我很担心，现在释然了。")
    assert reading.earlier == ("anxiety",) and reading.current == ("relief",)
    assert reading.relation == "shift"
    assert read_affect("我心里一暖，觉得很感动。").current == ("touched",)
    assert read_affect("我真的舍不得。").current == ("longing",)
    assert read_affect("我觉得五味杂陈。").current == ("ambivalence",)


def test_continuation_doesnt_invent_new_feeling_or_plans():
    rel = make("刚结束，心里像突然空了下来。", "之前那么专注，一下子停下来也有点不习惯。", "我听着。")
    rel.converse(user_message="我终于考过了，可突然觉得空落落。", learn_unknown=False)
    out = rel.converse(user_message="之前每天都在复习，今天结束以后反而不知道做什么了。", learn_unknown=False)
    assert out["affective_reading"]["current"] == []
    assert out["affective_reading"]["earlier"] == ["emptiness"]
    assert out["affective_reading"]["relation"] == "continuation"
    assert "不急着安排计划" in rel.ctx.llm.calls[-1]["system"]
    out = rel.converse(user_message="我只是想聊聊，不想急着找下一件事做。", learn_unknown=False)
    assert "简短" in rel.ctx.llm.calls[-1]["system"]
    assert out["llm_calls"] == 1


def test_eased_not_invented_positive_emotion():
    reading = read_affect("以前我很焦虑，但现在不焦虑了。")
    assert reading.relation == "eased"
    assert not reading.current and reading.earlier == ("anxiety",)
    assert "不擅自推断开心" in reading.guide()


def test_explicit_non_affective_cue_does_not_fall_back_to_coarse_emotion():
    rel = make("知道了，不必把它当成现在的感受。")
    out = rel.converse(user_message="我不想焦虑。", learn_unknown=False)
    assert out["affective_reading"]["intent"] == "non_affective"
    assert out["expression_plan"]["scene"] == "neutral"


def test_preference_instruction_then_current_feeling_uses_actual_present():
    reading = read_affect("以后我焦虑时希望你少给建议，但现在我很开心。")
    assert reading.current == ("joy",) and reading.intent == "normal"
    assert reading.scene == "joy"


def test_preference_instruction_does_not_override_later_practical_request():
    rel = make("好，先写下一句话再练习。")
    out = rel.converse(
        user_message="以后我焦虑时希望你先听我说，但是现在给我一个具体办法。",
        learn_unknown=False,
    )
    assert out["llm_calls"] == 1
    assert "优先完成本轮明确请求" in rel.ctx.llm.calls[-1]["system"]


def test_narrow_trim_preserves_substantive_text_no_extra_call():
    rel = make("恭喜你，考试终于结束了，一下子停下来可能有点不适应。")
    out = rel.converse(user_message="我终于考过了，可突然觉得空落落。", learn_unknown=False)
    assert out["expression_diversity"]["contrast_opening_trimmed"]
    assert out["text"].startswith("考试终于结束了")
    assert out["llm_calls"] == 1


def test_trim_preserves_explicit_celebration_mixed_joy_and_short_answers():
    from agh_cgk.user_relation.nuance import trim_contrast_opening

    reading = read_affect("我终于考过了，可突然觉得空落落。")
    answer = "恭喜你，考试终于结束了，这份努力值得庆祝。"
    assert trim_contrast_opening(answer, "请恭喜我", reading) == (answer, False)
    assert trim_contrast_opening("恭喜你，真好。", "", reading) == ("恭喜你，真好。", False)
    reading = read_affect("终于考过了，我很开心又空落落的。")
    assert trim_contrast_opening(answer, "", reading) == (answer, False)


def test_large_input_abstains_from_extra_reading():
    assert read_affect("我很焦虑。" * 1000).intent == "non_affective"


def test_premature_celebration_gets_one_optional_repair():
    rel = make("恭喜你，努力终于有了回报。", "刚考完突然空下来，反而不习惯也可以慢慢说。")
    out = rel.converse(user_message="我终于考过了，可突然觉得空落落。", learn_unknown=False)
    assert out["revision"] == "emotion_repaired"
    assert out["llm_calls"] == 2 and out["llm_retry_kind"] == "optional"
    assert "空下来" in out["text"]
    assert not out["expression_warnings"]


def test_premature_celebration_budget_deferred_instead_of_canned_substitution():
    rel = make("恭喜你，努力终于有了回报。", optional_revision_limit=0)
    out = rel.converse(user_message="我终于考过了，可突然觉得空落落。", learn_unknown=False)
    assert out["revision"] == "cost_deferred"
    assert out["llm_calls"] == 1
    assert "premature_celebration" in out["expression_warnings"]
    assert not out["expression_diversity"]["contrast_opening_trimmed"]


def test_repair_must_address_contrast_not_merely_avoid_congratulation():
    rel = make("恭喜你，努力终于有了回报。", "这感觉我懂。")
    out = rel.converse(user_message="我终于考过了，可突然觉得空落落。", learn_unknown=False)
    assert out["revision"] == "emotion_unresolved"
    assert out["llm_calls"] == 2
    assert "premature_celebration" in out["expression_warnings"]
    assert out["expression_diversity"]["contrast_acknowledged"] is False


def test_short_practical_followup_receives_actual_user_context_not_invented_topic():
    rel = make("有机会可以试试看。", "确实会有点担心。", "先看看报名的截止日期。", focused_context=True)
    rel.converse(user_message="我想报名参加画画比赛。", learn_unknown=False)
    rel.converse(user_message="我也想试试看，不过有点担心。", learn_unknown=False)
    out = rel.converse(user_message="这次直接告诉我怎么开始。", learn_unknown=False)
    call = rel.ctx.llm.calls[-1]
    assert "画画比赛" in call["prompt"]
    assert "试试看" in call["prompt"]
    assert "有机会可以试试看" not in call["prompt"]
    assert "不猜任务" in call["system"]
    assert out["llm_calls"] == 1


def test_simultaneous_explicit_cues_do_not_inherit_vague_unrelated_history():
    previous = "我对工作很焦虑。"
    reading = read_affect("我有点内疚，但还是很感激。", previous)
    assert reading.current == ("guilt", "gratitude")
    assert reading.relation == "coexist" and not reading.earlier
    shift = read_affect("之前很焦虑，但现在又开心又紧张。", previous)
    assert shift.relation == "shift" and shift.earlier == ("anxiety",)
