"""Explicit read-only host preflight for next-generation contextual style.

Not a registered model tool or global system-prompt hook. The authorized
host supplies the authenticated current reply context and a fixed private
episode allowlist. No raw emotions, messages or evidence IDs leave SQLite.
"""

import argparse
import json
import sqlite3
import sys
import time
from contextlib import closing
from pathlib import Path

from ..runtime.budget import _identifier, _integer
from .affect_memory import AffectTimeline, response_guidance
from .dialogue import contextual_style_suffix

PROTOCOL = "agh-cgk.dsh-next-context/1"


def lookup(request, path: Path, *, principal, scope, allowed_episodes, owner_consent: bool, now_ms, max_age_ms):
    if (
        owner_consent is not True
        or type(request) is not dict
        or set(request)
        != {
            "protocol",
            "context",
            "episode",
            "source_kind",
            "mode",
            "hidden_context_needed",
        }
    ):
        raise PermissionError("explicit private host contract required")
    if request["protocol"] != PROTOCOL or type(request["hidden_context_needed"]) is not bool:
        raise ValueError("invalid request")
    for v in (principal, scope, request["context"], request["episode"], request["source_kind"], request["mode"]):
        _identifier(v)
    _integer(now_ms)
    _integer(max_age_ms)
    if max_age_ms > 7 * 86400000 or type(allowed_episodes) is not tuple or not 1 <= len(allowed_episodes) <= 64:
        raise ValueError("bounded age and owner episode allowlist required")
    for pair in allowed_episodes:
        if type(pair) is not tuple or len(pair) != 2:
            raise ValueError("typed episode pair required")
        for v in pair:
            _identifier(v)
    if (request["context"], request["episode"]) not in allowed_episodes:
        raise PermissionError("episode not owner approved")
    result = {
        "ok": True,
        "protocol": PROTOCOL,
        "backend": "actual-python-cgk-next",
        "suffix": "",
        "model_calls": 0,
        "state_written": False,
    }
    # Do not even open the personal database in non-direct, draft, quoted
    # or already-explicit contexts. Source kind must be verified by the host,
    # never inferred from arbitrary input by this bridge.
    if request["source_kind"] != "direct-user" or request["mode"] != "reply" or not request["hidden_context_needed"]:
        return result
    path = Path(path)
    if not path.is_absolute() or not path.is_file() or path.resolve(strict=True) != path:
        raise PermissionError("protected existing database required")
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)) as db, db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("SELECT principal,scope FROM cognitive_host_identity WHERE id=1").fetchone() != (
            principal,
            scope,
        ):
            raise PermissionError("owner identity mismatch")
        # Single read snapshot for identity and currently visible episode.
        state = AffectTimeline._current_transition_in_db(
            db,
            scope,
            principal,
            request["context"],
            request["episode"],
            effective_ms=now_ms,
            known_ms=now_ms,
            max_age_ms=max_age_ms,
        )
        guidance = {
            **response_guidance(state, speaker=principal, humor_opt_in=False, no_humor=True),
            "state": state["state"],
            "evidence": state["evidence"],
        }
    result["suffix"] = contextual_style_suffix(
        guidance,
        current_speaker=principal,
        hidden_context_needed=True,
        authorized=True,
    )
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--principal", required=True)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--episode", action="append", required=True)
    parser.add_argument("--max-age-ms", type=int, required=True)
    parser.add_argument("--owner-consent", action="store_true")
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(8193)
        if len(raw) > 8192:
            raise ValueError("request too large")
        approved = [json.loads(v) for v in args.episode]
        if any(type(v) is not list for v in approved):
            raise ValueError("episode must be a JSON pair")
        out = lookup(
            json.loads(raw),
            args.db,
            principal=args.principal,
            scope=args.scope,
            allowed_episodes=tuple(tuple(v) for v in approved),
            owner_consent=args.owner_consent,
            now_ms=time.time_ns() // 1000000,
            max_age_ms=args.max_age_ms,
        )
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, sqlite3.Error):
        out = {"ok": False, "protocol": PROTOCOL, "error": "private contextual preflight unavailable"}
    sys.stdout.write(json.dumps(out, ensure_ascii=False, separators=(",", ":")) + "\n")
    return 0 if out["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
