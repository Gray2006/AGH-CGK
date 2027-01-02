import pytest

from agh_cgk.cognitive.dialogue import DialogueFrame
from agh_cgk.cognitive.draft_guard import DraftEvidence, RequiredClause, check_draft_evidence
from agh_cgk.cognitive.output_review import review_without_generation


def test_actual_role_inversion_and_size_regressions_with_explicit_host_contract():
    frame = DialogueFrame("draft", "owner", "recipient", direct_draft=True)
    role = DraftEvidence(
        clauses=(RequiredClause("submit", ("我",), ("交", "提交"), ("校样",)),), required_groups=(("周五",),)
    )
    assert not check_draft_evidence(role, "周五请交校样，谢谢！", authorized=True)["eligible"]
    assert check_draft_evidence(role, "我会在周五提交校样，谢谢。", authorized=True)["eligible"]
    wrong = review_without_generation(
        "代我给编辑写消息", "周五请交校样，谢谢！", frame, draft_evidence=role, authorized=True
    )
    assert wrong.withheld and wrong.model_calls == 0
    direction = DraftEvidence(required_groups=(("换小一码", "换小一号"),), forbidden_literals=("换大一码",))
    assert not check_draft_evidence(direction, "请问现在可以换大一码吗？", authorized=True)["eligible"]
    assert check_draft_evidence(direction, "您好，我想换小一码。", authorized=True)["eligible"]
    with pytest.raises(PermissionError):
        review_without_generation(
            "普通聊天", "你好", DialogueFrame("reply", "assistant", "owner"), draft_evidence=role, authorized=True
        )


def test_simple_negation_does_not_false_flag_known_item():
    evidence = DraftEvidence(required_groups=(("薄荷",),), forbidden_assertions=("鲜花",))
    assert check_draft_evidence(evidence, "我会带一盆薄荷给你，不是鲜花。", authorized=True)["eligible"]
    assert not check_draft_evidence(evidence, "我会带一盆薄荷和鲜花。", authorized=True)["eligible"]
