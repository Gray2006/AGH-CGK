"""Independent synthetic high precision controls for the opt-in soft diagnostic."""
import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy
from agh_cgk.user_relation.quality import DialogueQualityChecker, possible_unwanted_advice


@pytest.mark.parametrize(("query","reply"),[
    ("今天只想吐槽，不用建议。我的布料染坏了。", "可惜了。不过，可以考虑换一个染法。"),
    ("这次不要建议。我刚把盆栽碰倒了。", "你应该先把盆栽换个位置。"),
    ("暂时只想聊聊。排球输了。", "还是挺难受的。建议你换个训练计划。"),
    ("给我个具体方法，不过现在不要建议。", "你最好先列一份计划。"),
])
def test_explicit_positive(query,reply):
    assert possible_unwanted_advice(query,reply)


@pytest.mark.parametrize(("query","reply"),[
    ("今天只想吐槽，不用建议。我的布料染坏了。", "你可以慢慢说。"),
    ("今天只想吐槽，不用建议。我的布料染坏了。", "你可以不急着回答。"),
    ("今天只想吐槽，不用建议。我的布料染坏了。", "不建议你现在动手。"),
    ("今天只想吐槽，不用建议。我的布料染坏了。", "你提到过“可以考虑买染料”。"),
    ("朋友提到：不要建议。", "可以考虑换个话题。"),
    ("今天只想吐槽，不用建议。", "你可以放心，我听着。"),
    ("朋友说不要建议。我该怎么办？", "你可以先问他要不要聊聊。"),
    ("同事说：“不要建议。”", "可以考虑先了解他的意思。"),
    ("他说不要建议。", "可以考虑换个话题。"),
    ("如果我说不要建议，你会怎么回答？", "可以考虑讲另一个例子。"),
    ("先不要建议，不过现在给我一个具体办法。", "你可以先整理抽屉。"),
    ("以后不要建议。", "可以考虑先收好工具。"),
    ("帮我写一句‘不要建议’的台词。", "可以考虑改成别催我。"),
    ("我不要你只是听我说，给我个方案。", "建议你先列出优先级。"),
    ("不要建议这个牌子，帮我推荐另一款。", "你可以试试另一款。"),
    ("你是不是不想听建议？", "可以考虑把问题写下来。"),
])
def test_abstain_ambiguous_and_invited(query,reply):
    assert not possible_unwanted_advice(query,reply)


def test_actual_entry_soft_only_and_feedback_not_eligible():
    q="今天只想吐槽，不用建议。我的布料染坏了。"
    reply="可惜了。不过，可以考虑换一个染法。"
    old=chat(reply)
    new=chat(reply,grounded_dialogue=True,longitudinal_feedback=True)
    a=old.converse(user_message=q,learn_unknown=False,retry_repetition=False)
    b=new.converse(user_message=q,learn_unknown=False,retry_repetition=False)
    assert a["text"]==b["text"]==reply and a["llm_calls"]==b["llm_calls"]==1
    assert not any(w.startswith("intent_advice:") for w in a["quality_warnings"])
    assert any(w.startswith("intent_advice:") for w in b["quality_warnings"])
    assert "expression" in new.dialogue.outcomes.rows[b["response_id"]]["flags"]
    assert new.ctx.store.verify()


def test_private_no_new_warning():
    r=chat("可以考虑换一个办法。",grounded_dialogue=True,longitudinal_feedback=True)
    r.ctx.privacy=PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    out=r.converse(user_message="今天只想聊聊，不用建议。",learn_unknown=False,retry_repetition=False)
    assert out["llm_calls"]==1
    assert not any(w.startswith("intent_advice:") for w in out["quality_warnings"])
    assert not r.dialogue.outcomes.rows


def test_checker_default_preserved_and_explicit_optin_local():
    checker=DialogueQualityChecker()
    q="今天只想聊聊，不用建议。"
    a="可以考虑先做个计划。"
    assert not any(w.startswith("intent_advice:") for w in checker.check(query=q,reply=a,remember=False).warnings)
    assert any(w.startswith("intent_advice:") for w in checker.check(
        query=q,reply=a,remember=False,listen_advice_warning=True).warnings)
