"""Opt-in read-only bridge for the next-generation private lexicon.

Not registered by the stable plugin, never learns or invokes a model.
Owner configuration selects a protected existing principal, scope and allowed
terms. Tool arguments cannot alter identity, scope, or timestamps.
"""

import argparse
import json
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from .dialogue import LexicalQuery, answer_lexical_query
from .lexicon import ScopedLexicon, _term

PROTOCOL = "agh-cgk.dsh-next-word/1"


def lookup(request, path: Path, *, principal, scope, allowed_terms, owner_consent: bool, now_ms: int):
    if owner_consent is not True or type(request) is not dict or set(request) != {"protocol", "term", "contexts"}:
        raise PermissionError("explicit private owner configuration required")
    if request["protocol"] != PROTOCOL or type(request["contexts"]) is not list:
        raise ValueError("invalid request")
    if type(allowed_terms) is not tuple or not 1 <= len(allowed_terms) <= 64:
        raise ValueError("bounded owner allowlist required")
    if _term(request["term"]) not in {_term(v) for v in allowed_terms}:
        raise PermissionError("term not owner-approved")
    path = Path(path)
    if not path.is_absolute() or not path.is_file() or path.resolve(strict=True) != path:
        raise PermissionError("protected existing database required")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=10)) as db:
        db.execute("PRAGMA query_only=ON")
        identity = db.execute("SELECT principal,scope FROM cognitive_host_identity WHERE id=1").fetchone()
        if identity != (principal, scope):
            raise PermissionError("owner identity mismatch")
    lex = ScopedLexicon(path, read_only=True)
    result = answer_lexical_query(
        lex,
        LexicalQuery(scope, principal, request["term"], tuple(request["contexts"]), now_ms, now_ms),
        authorized=True,
    )
    # The host may have corrected a model-supplied term from its actual
    # direct user turn. Bind the reply to the exact term, not to the model's
    # original argument, so a following generation can see the distinction.
    text = f"“{request['term']}”在当前场景是指{result.meaning}。" if result.state == "resolved" else result.text
    return {
        "ok": True,
        "protocol": PROTOCOL,
        "backend": "actual-python-cgk-next",
        "state": result.state,
        "term": request["term"],
        "meaning": result.meaning,
        "text": text,
        "model_calls": 0,
        "state_written": False,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--principal", required=True)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--allow", action="append", required=True)
    parser.add_argument("--owner-consent", action="store_true")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise ValueError("request too large")
        out = lookup(
            json.loads(raw),
            args.db,
            principal=args.principal,
            scope=args.scope,
            allowed_terms=tuple(args.allow),
            owner_consent=args.owner_consent,
            now_ms=time.time_ns() // 1000000,
        )
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, sqlite3.Error):
        out = {"ok": False, "protocol": PROTOCOL, "error": "private CGK lookup unavailable"}
    sys.stdout.write(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0 if out["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
