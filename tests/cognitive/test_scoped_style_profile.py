import pytest

from agh_cgk.cognitive.dialogue import DialogueFrame, scoped_style_profile


def test_scoped_style_only_known_role_or_intent():
    assert scoped_style_profile(DialogueFrame("reply", "assistant", "owner"), authorized=True) is None
    assert scoped_style_profile(DialogueFrame("draft", "owner", "friend"), authorized=True) is None
    draft = DialogueFrame("draft", "owner", "friend", direct_draft=True)
    assert "行为主体" in scoped_style_profile(draft, authorized=True)
    listen = DialogueFrame("reply", "assistant", "owner", "listen", "owner")
    assert "不提建议" in scoped_style_profile(listen, authorized=True)
    with pytest.raises(PermissionError):
        scoped_style_profile(listen, authorized=False)
