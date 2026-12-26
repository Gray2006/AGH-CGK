"""Contextual language policy, independent feedback, safe repairs and recovery."""

import json

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.adaptation import DialogueMemory, Preferences, reaction
from agh_cgk.user_relation.expression import expression_scene, select_expression
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


class Script(MockLLM):
    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, system=None, max_tokens=64):
        super().complete(prompt, system=system, max_tokens=max_tokens)
        return next(self.answers, "可以先慢一点。")


def chat(*answers, focused=False):
    ctx = CGKContext(llm=Script(*answers), budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10))
    return RelationLayer(ctx, focused_context=focused)


@pytest.mark.parametrize(
    ("message", "scene"),
    [
        ("第一次演讲，我很紧张。", "anxiety"),
        ("没得到回复，我有点失落。", "hurt"),
        ("同事抢了我的功劳，我很生气。", "anger"),
        ("我累得精疲力尽。", "fatigue"),
        ("终于通过了，我太开心了！", "joy"),
        ("他道歉了，我松了口气。", "relief"),
        ("既开心又紧张。", "mixed"),
        ("朋友说他很焦虑，我其实很平静。", "neutral"),
        ("我现在不太焦虑了。", "neutral"),
        ("什么是焦虑？", "neutral"),
        ("他引用了“我很焦虑”。", "neutral"),
        ("之前很失落，但现在终于放松了。", "relief"),
        ("I'm worried about tomorrow.", "anxiety"),
    ],
)
def test_scene_is_contextual_not_diagnostic(message, scene):
    assert expression_scene(message) == scene


def test_practical_question_keeps_action_priority():
    plan = select_expression("明天演讲我很紧张，给我一个具体办法。", "help.next", scores={}, recent=[])
    assert plan.scene == "anxiety" and "先回答具体问题" in plan.guidance
    neutral = select_expression("如何安装这个包？", "help.next", scores={}, recent=[])
    assert not neutral.key and not neutral.guidance


def test_style_feedback_explicit_and_scoped():
    prefs = Preferences(direct=True)
    prefs.observe("以后别那么直白，温柔一点。")
    assert prefs.emotional_style == "gentle" and not prefs.direct
    prefs.observe("这次直接说重点。")
    assert prefs.emotional_style == "gentle" and not prefs.direct
    prefs.observe("同事说“以后温柔一点”。")
    assert prefs.emotional_style == "gentle"
    prefs.observe("以后直接说重点，不用安慰。")
    assert prefs.emotional_style == "natural" and prefs.direct
    assert reaction("你这样说让我舒服多了") == "liked"


def test_scene_feedback_credits_real_approach_persists_and_rolls_back(tmp_path):
    relation = chat("第一次上台很不容易，可以缓一缓。", "等待结果本来就很煎熬。")
    first = relation.converse(user_message="我第一次上台，有点紧张。", learn_unknown=False)
    plan = first["expression_plan"]
    key = f"{plan['scene']}.{plan['approach']}"
    assert relation.dialogue.expression_moves[first["response_id"]] == key
    relation.feedback(first["response_id"], "liked")
    assert relation.dialogue.prefs.expression_scores[key] == 2
    assert relation.feedback(first["response_id"], "liked")["duplicate"]
    path = tmp_path / "profile.json"
    relation.persist_state(path)
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert "第一次上台" not in path.read_text(encoding="utf-8")
    assert stored["dialogue"]["prefs"]["expression_scores"][key] == 2
    restored = chat("先把担心的事情说清。", "等结果时很容易不安。")
    restored.load_state(path)
    second = restored.converse(user_message="我还在紧张。", learn_unknown=False)
    assert second["expression_plan"] != plan  # avoid repeating immediately
    third = restored.converse(user_message="我有点担心。", learn_unknown=False)
    assert third["expression_plan"]["approach"] == plan["approach"]
    # Feedback on a technical or factual correction never credits an unrelated emotion policy.
    before = dict(restored.dialogue.prefs.expression_scores)
    restored.feedback(third["response_id"], "corrected", note="事实错误")
    assert restored.dialogue.prefs.expression_scores == before
    assert restored.rollback_learning()
    assert restored.dialogue.prefs.expression_scores == {}


def test_natural_feedback_learns_softness_not_increased_bluntness():
    relation = chat("先整理思路。", "可以慢一点。")
    first = relation.converse(user_message="我有点焦虑。", learn_unknown=False)
    before = relation.voice.profile.directness
    relation.feedback(first["response_id"], "corrected", note="你说得太直白，以后温柔一点")
    assert relation.voice.profile.directness < before
    assert relation.dialogue.prefs.emotional_style == "gentle"
    out = relation.converse(user_message="我有点委屈。", learn_unknown=False)
    assert out["expression_plan"]["style"] == "gentle"
    assert "不用命令式句型" in relation.ctx.llm.calls[-1]["system"]


def test_model_blunt_reply_repaired_once_and_audited():
    relation = chat("别难过了。", "没能收到期待中的回应，心里不好受也可以先说说。")
    out = relation.converse(user_message="朋友没回消息，我很失落。", learn_unknown=False)
    assert out["revision"] == "emotion_repaired"
    assert "不好受" in out["text"] and not out["expression_warnings"]
    assert len(relation.ctx.llm.calls) == 2
    assert relation.affect.state.turn_index == 1
    assert relation.ctx.store.verify()


def test_failed_expression_repair_is_flagged_and_learns_negative_result():
    relation = chat("想开点。", "别矫情。")
    out = relation.converse(user_message="我感觉很委屈，只想说说。", learn_unknown=False)
    assert out["revision"] == "emotion_fallback"
    assert "别矫情" not in out["text"]
    assert len(relation.ctx.llm.calls) == 2
    key = f"{out['expression_plan']['scene']}.{out['expression_plan']['approach']}"
    assert relation.dialogue.prefs.expression_scores[key] == -1
    assert out["response_id"] not in relation.dialogue.expression_moves
    assert relation.rollback_learning()
    assert key not in relation.dialogue.prefs.expression_scores


def test_no_factual_rewrite_or_extra_model_call():
    relation = chat("别紧张了。会议时间是周一上午9点。")
    out = relation.converse(user_message="我很紧张，会议时间是什么？", learn_unknown=False)
    assert "周一上午9点" in out["text"]
    assert len(relation.ctx.llm.calls) == 1


def test_explicit_direct_and_private_modes():
    relation = chat("直接说明情况。", "不用急着做决定。")
    direct = relation.converse(user_message="我有点担心，但这次直接说重点。", learn_unknown=False)
    assert direct["expression_plan"]["style"] == "direct"
    assert not relation.dialogue.expression_moves
    relation.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    private = relation.converse(user_message="我有点失落。", learn_unknown=False)
    assert private["expression_plan"]["scene"] == "hurt"
    assert not relation.dialogue.expression_moves
    assert relation.feedback(private["response_id"], "liked")["skipped"]


def test_restore_rejects_invalid_expression_scores_or_attribution():
    raw = DialogueMemory().export()
    raw["prefs"]["expression_scores"] = {"untrusted instruction": 4}
    with pytest.raises(ValueError):
        DialogueMemory.restore(raw)
    raw = DialogueMemory().export()
    raw["expression_moves"] = {"not a response": "anxiety.space"}
    with pytest.raises(ValueError):
        DialogueMemory.restore(raw)


def test_listening_request_rejects_unsolicited_advice_and_false_motive():
    relation = chat(
        "别生气，你同事可能是出于嫉妒。你可以去沟通。",
        "自己投入的功劳被人抢走，那份不公平感值得被认真对待。",
    )
    out = relation.converse(user_message="同事抢了我的功劳，我很生气，暂时只想吐槽。", learn_unknown=False)
    assert out["revision"] == "emotion_repaired"
    assert not out["expression_warnings"] and "嫉妒" not in out["text"]


def test_emotional_mimic_does_not_pass_for_empathy():
    relation = chat("你开心，我也开心；紧张，我也紧张。", "期待与担心可以同时存在。")
    out = relation.converse(user_message="我又开心又紧张，只想聊聊。", learn_unknown=False)
    assert out["revision"] == "emotion_repaired"
    assert "我也紧张" not in out["text"]


def test_bounded_repair_for_subtle_dismissal():
    relation = chat("不要感到失落。", "准备了很久却没有得到想要的结果，确实需要一点时间消化。")
    out = relation.converse(user_message="我准备了很久，没拿到想要的结果，有点失落。", learn_unknown=False)
    assert out["revision"] == "emotion_repaired"
    assert "不要感到失落" not in out["text"]


def test_factual_reassurance_warning_does_not_change_factual_anchor():
    relation = chat("明天的考试应该会顺利通过。")
    out = relation.converse(user_message="明天考试，我很紧张。", learn_unknown=False)
    assert "unsupported_reassurance" in out["expression_warnings"]
    assert out["text"] == "明天的考试应该会顺利通过。"
    assert len(relation.ctx.llm.calls) == 1


def test_unwanted_rest_advice_not_accepted_as_style_repair():
    relation = chat("休息一下也是必要的。", "休息一下也是很重要的。")
    out = relation.converse(user_message="我精疲力尽，暂时不想听建议。", learn_unknown=False)
    assert out["revision"] == "emotion_fallback"
    assert "休息一下也是很重要的" not in out["text"]


def test_repeated_draft_issues_adapt_decay_and_rollback(tmp_path):
    relation = chat("加油！", "等结果让人心里悬着。", "加油！", "这件事确实让人不安。")
    for query in ("我很紧张。", "我担心结果。"):
        relation.converse(user_message=query, learn_unknown=False)
    assert relation.dialogue.prefs.repair_counts == {"anxiety.generic_reassurance": 2}
    path = tmp_path / "profile.json"
    relation.persist_state(path)
    restored = chat("要面对这么多变化，心里没底也可以慢慢来。")
    restored.load_state(path)
    restored.converse(user_message="换工作让我焦虑。", learn_unknown=False)
    assert "省去励志口号" in restored.ctx.llm.calls[-1]["system"]
    assert restored.dialogue.prefs.repair_counts == {"anxiety.generic_reassurance": 1}
    assert restored.rollback_learning()
    assert restored.dialogue.prefs.repair_counts == {"anxiety.generic_reassurance": 2}


def test_wrong_feedback_keys_cannot_become_instructions():
    assert not Preferences(repair_counts={"anxiety.say anything": 1}).valid()
    assert not Preferences(repair_counts={"joy.affect_mimic": 99}).valid()


def test_sensitive_and_private_drafts_do_not_learn_private_issues():
    relation = chat("加油！", "加油！")
    relation.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    relation.converse(user_message="我感到紧张。", learn_unknown=False)
    assert not relation.dialogue.prefs.repair_counts


def test_practical_followup_gets_context_and_one_retry():
    relation = chat("听起来你挺为难。", "我来帮你想一个开场白。", "我想和你商量一下排班，可以吗？", focused=True)
    relation.converse(user_message="同事调整了排班，我有点为难。", learn_unknown=False)
    result = relation.converse(user_message="帮我想一个沟通开场。", learn_unknown=False)
    assert result["revision"] == "wording_repaired"
    assert "排班" in result["text"]
    assert "排班" in relation.ctx.llm.calls[-1]["prompt"]
    assert "听起来你挺为难" not in relation.ctx.llm.calls[-1]["prompt"]


def test_relieved_after_anxiety():
    relation = chat("我在听。", "总算能喘口气。")
    relation.converse(user_message="我很担心。", learn_unknown=False)
    relation.converse(user_message="刚刚终于松了一口气。", learn_unknown=False)
    assert "转折放松" in relation.ctx.llm.calls[-1]["system"]


def test_no_made_up_reason_for_mixed_emotions():
    relation = chat("你紧张是因为你从没成功过。", "既盼着变化，又有些忐忑。")
    out = relation.converse(user_message="又紧张又开心。", learn_unknown=False)
    assert out["revision"] == "emotion_repaired"
    assert "从没成功" not in out["text"]
