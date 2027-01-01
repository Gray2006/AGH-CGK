"""Independent synthetic mechanism controls, different from the frozen model trial."""
from pathlib import Path

import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation.notebook import LocalNotebook
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

SAVE = "请记住，制作木偶又叫小木偶，让我很自豪。"
ASK = "还记得我做小木偶时的心情吗？"


def opts(path: Path):
    return {"notebook": LocalNotebook(path / "notes.sqlite", automatic=True), "open_memory": True}


def test_both_optins_named_and_note_roundtrip(tmp_path):
    r = chat("很有成就感。", **opts(tmp_path))
    out = r.converse(user_message=SAVE, learn_unknown=False)
    assert out.get("note_status") is None
    assert len(r.dialogue.prefs.named_events) == 1
    assert r.converse(user_message="记住：工坊要带白色棉线")["note_status"] == "saved"
    r.persist_state(tmp_path / "state")
    state = (tmp_path / "state").read_text()
    assert "制作木偶" not in state and "小木偶" not in state
    r = chat(**opts(tmp_path))
    r.load_state(tmp_path / "state")
    r.ctx.llm = None
    recalled = r.converse(user_message=ASK)
    assert "自豪" in recalled["text"] and recalled["llm_calls"] == 0
    assert "白色棉线" in r.converse(user_message="回忆：白色棉线")["text"]
    r.forget_named_event("小木偶")
    assert not r.dialogue.prefs.named_events
    while r.rollback_learning():
        assert not r.dialogue.prefs.named_events
    assert r.converse(user_message="回忆：白色棉线")["note_status"] == "recalled"


@pytest.mark.parametrize("text", [
    "请记住，密码又叫小密码，让我很自豪。",
    "请记住，制作木偶又叫小木偶，让我很自豪。不要保存。",
    "请记住，制作木偶又叫小木偶，让我很快乐。",
])
def test_original_deny_still_blocks_invalid_or_untrusted(text, tmp_path):
    r = chat(**opts(tmp_path))
    assert r.converse(user_message=text)["note_status"] == "blocked"
    assert not r.dialogue.prefs.named_events
    assert not r.ctx.llm.calls


def test_private_never_routes_to_named(tmp_path):
    r = chat(**opts(tmp_path))
    r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    assert r.converse(user_message=SAVE)["note_status"] == "private"
    assert not r.dialogue.prefs.named_events
    assert not r.ctx.llm.calls


def test_ordinary_notebook_default_preserved(tmp_path):
    r = chat(notebook=LocalNotebook(tmp_path / "n"))
    assert r.converse(user_message=SAVE)["note_status"] == "blocked"
    assert r.converse(user_message="记住：制作木偶")["note_status"] == "saved"
    assert not r.dialogue.prefs.named_events


def test_named_alias_conflict_never_overwrites(tmp_path):
    r = chat("好。", "好。", **opts(tmp_path))
    r.converse(user_message=SAVE, learn_unknown=False)
    before = dict(r.dialogue.prefs.named_events)
    r.converse(user_message="请记住，编织布偶又叫小木偶，让我很难过。", learn_unknown=False)
    assert r.dialogue.prefs.named_events == before
    assert "自豪" in r.converse(user_message=ASK)["text"]


def test_colon_is_still_explicit_notebook_command(tmp_path):
    r = chat(**opts(tmp_path))
    assert r.converse(user_message="记住：制作木偶")["note_status"] == "saved"
    assert not r.dialogue.prefs.named_events
