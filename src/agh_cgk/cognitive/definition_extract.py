"""Narrow zero-model extraction of explicit personal definition observations.

This only proposes unconfirmed evidence from host-authenticated direct text;
it is deliberately not general NLP or an automatic personal-memory writer.
"""

import hashlib
import json
import re

from ..runtime.budget import _identifier, _integer
from .lexicon import Sense, _tags, _term


def _patterns():
    result = []
    for left, right in (("“", "”"), ("「", "」")):
        # Exclude nested or alternate quotes, line breaks, and controls.
        def quoted(name, maximum, left=left, right=right):
            return re.escape(left) + rf"(?P<{name}>[^“”「」\r\n\x00-\x1f]{{1,{maximum}}})" + re.escape(right)

        context = quoted("context", 64)
        term = quoted("term", 64)
        meaning = quoted("meaning", 256)
        result.append(re.compile(rf"在{context}(?:里|中)[，,]我说的{term}指的是{meaning}[。.]?"))
        result.append(re.compile(rf"在{context}(?:里|中)[，,]我用{term}表示{meaning}[。.]?"))
    return tuple(result)


_PATTERNS = _patterns()


def explicit_definition_observation(
    text, *, scope, speaker, contexts, source, event_id, effective_ms, known_ms, source_kind, mode, authorized: bool
):
    if authorized is not True:
        raise PermissionError("explicit host learning permission required")
    for v in (scope, speaker, source, event_id):
        _identifier(v)
    _integer(effective_ms)
    _integer(known_ms)
    if source_kind != "direct-user" or mode != "conversation":
        return None
    if type(text) is not str or len(text) > 1024:
        return None
    allowed = set(_tags(contexts))
    for pattern in _PATTERNS:
        match = pattern.fullmatch(text.strip())
        if match is None:
            continue
        context, term, meaning = (match.group(x) for x in ("context", "term", "meaning"))
        try:
            if _term(context) not in allowed:
                return None
            _identifier(term)
            _identifier(meaning)
        except ValueError:
            return None
        # One stable pending sense within a verified context. Changing actual
        # quoted meaning becomes a separate independent, reviewable observation.
        key = json.dumps([scope, speaker, _term(term), _term(context)], ensure_ascii=False, separators=(",", ":"))
        identity = "literal-" + hashlib.sha256(key.encode()).hexdigest()
        return Sense(
            event_id,
            scope,
            speaker,
            term,
            identity,
            meaning,
            (context,),
            source,
            effective_ms,
            known_ms,
            False,
            "user_observation",
        )
    return None
