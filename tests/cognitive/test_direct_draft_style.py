import pytest

from agh_cgk.cognitive.dialogue import DialogueFrame, direct_draft_style


def test_only_explicit_direct_draft_chooses_replacement_style():
    reply = DialogueFrame("reply", "assistant", "person")
    normal = DialogueFrame("draft", "person", "organizer")
    direct = DialogueFrame("draft", "person", "organizer", direct_draft=True)
    assert direct_draft_style(reply, authorized=True) is None
    assert direct_draft_style(normal, authorized=True) is None
    assert "直接发送" in direct_draft_style(direct, authorized=True)
    with pytest.raises(PermissionError):
        direct_draft_style(direct, authorized=False)
