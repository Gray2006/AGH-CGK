import pytest
from test_kernel import create

from agh_cgk.cognitive.lexicon import Sense
from agh_cgk.cognitive.recall import explicit_recall_query


def query(text, terms, authorized=True):
    return explicit_recall_query(
        text, terms, scope="private", speaker="alice", effective_ms=2, known_ms=2, authorized=authorized
    )


def test_explicit_router_known_ambiguous_and_refuses_non_recall(tmp_path):
    k = create(tmp_path / "kernel")
    terms = {"纸鹤": ("学习",), "灯塔": ("写稿",)}
    assert k.recall_text("今天心情不错。", terms, effective_ms=2, known_ms=2, authorized=True) is None
    assert not k.status()["modules"]
    k.record_word(
        Sense("x", "private", "alice", "纸鹤", "meaning", "先检查笔记", ("学习",), "confirm", 1, 1, True),
        authorized=True,
    )
    known = k.recall_text(
        "还记得我以前说过，学习时“纸鹤”是什么意思吗？", terms, effective_ms=2, known_ms=2, authorized=True
    )
    assert known.state == "resolved" and known.meaning == "先检查笔记" and known.model_calls == 0
    unknown = k.recall_text("你还记得“纸鹤”是什么意思吗？", terms, effective_ms=2, known_ms=2, authorized=True)
    assert unknown.state == "ambiguous" and unknown.model_calls == 0
    assert k.budget.snapshot()["remaining_tokens"] == 1000
    with pytest.raises(PermissionError):
        k.recall_text("学习时“纸鹤”指什么？", terms, effective_ms=2, known_ms=2, authorized=False)
    assert query("“纸鹤”和“灯塔”都是什么意思？", terms) is None
    assert query("翻译：“纸鹤”是什么意思", terms) is None
    assert query("不要查“纸鹤”的含义", terms) is None
    assert query("不是学习场景，你还记得“纸鹤”吗？", terms) is None
    assert query("你还记得“学习”是什么意思吗？", {"学习": ("学习",)}).contexts == ()


def test_owner_config_bounds():
    with pytest.raises(ValueError):
        query("学习时“纸鹤”什么意思", {"纸鹤": ("学习", "学习")})
    with pytest.raises(ValueError):
        query("学习时“纸鹤”什么意思", {"纸鹤": ["学习"]})
    assert query("你还记得“未授权”是什么意思吗？", {"纸鹤": ("学习",)}) is None
