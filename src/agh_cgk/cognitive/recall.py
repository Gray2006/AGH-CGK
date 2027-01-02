"""Narrow owner-approved direct recall router, without a model or broad intent guess."""

import re
from collections.abc import Mapping

from ..runtime.budget import _identifier, _integer
from .dialogue import LexicalQuery

_EXCLUDED = re.compile(r"翻译|引用|示例|代码|别查|不要查|无需查|不想.{0,3}查|不需要.{0,3}查|假设|模拟")
_INQUIRY = re.compile(r"什么意思|指什么|含义|还记得|记得吗")


def explicit_recall_query(
    text,
    term_contexts: Mapping,
    *,
    scope,
    speaker,
    effective_ms,
    known_ms,
    authorized: bool,
):
    """Recognize one quoted, explicitly queried, host-approved private term.

    The host supplies the authenticated direct user text, never another
    conversation's message, a forwarded snippet or a model's guessed term.
    Return None for unrecognized or multiply addressed requests; do not claim
    general natural-language understanding.
    """
    if authorized is not True:
        raise PermissionError("explicit owner-approved private recall required")
    _identifier(scope)
    _identifier(speaker)
    _integer(effective_ms)
    _integer(known_ms)
    if not isinstance(term_contexts, Mapping) or not 1 <= len(term_contexts) <= 64:
        raise ValueError("bounded owner-approved terms required")
    for term, tags in term_contexts.items():
        _identifier(term)
        if type(tags) is not tuple or len(tags) > 16:
            raise ValueError("bounded explicit context tag tuple required")
        for tag in tags:
            _identifier(tag)
        if len(set(tags)) != len(tags):
            raise ValueError("duplicate context tag")
    if type(text) is not str or len(text) > 2000 or _EXCLUDED.search(text) or not _INQUIRY.search(text):
        return None
    matches = []
    for term, tags in term_contexts.items():
        quoted = (f"“{term}”", f"「{term}」", f'"{term}"', f"'{term}'")
        if not any(q in text for q in quoted):
            continue
        outside = text
        for q in quoted:
            outside = outside.replace(q, "")
        if any(prefix + tag in outside for tag in tags for prefix in ("不是", "不在", "并非", "非")):
            continue
        matches.append((term, tuple(tag for tag in tags if tag in outside)))
    if len(matches) != 1:
        return None
    term, contexts = matches[0]
    return LexicalQuery(scope, speaker, term, contexts, effective_ms, known_ms)
