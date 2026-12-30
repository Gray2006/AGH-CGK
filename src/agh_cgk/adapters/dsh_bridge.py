"""Bounded stdio bridge for a real DeepSeek Harness host; no model client.

The host owns model generation. This adapter reviews a supplied draft or learns
from explicitly enabled, completed host turns. It never substitutes a mock LLM.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import secrets
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any

from agh_cgk import __version__
from agh_cgk.events.signing import EventKeyRing
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer

PROTOCOL = "agh-cgk.dsh/1"
MAX_INPUT = 32000
MAX_STATE = 2 << 20
MAX_RECEIPTS = 4096


def _hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _encode(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")


def _chat() -> RelationLayer:
    # Fresh in-process audit key; no demo secret or model/retriever credentials.
    return RelationLayer(
        CGKContext(ring=EventKeyRing({"cgk": secrets.token_bytes(32)}), llm=None),
        remember_emotions=False,
        longitudinal_feedback=True,
    )


def _guidance(chat: RelationLayer) -> str:
    prefs = chat.dialogue.prefs
    return prefs.guidance(prefs.choose("talk", []), style="normal", include_move=False, allow_humor=False)[:500]


def _check_text(value: Any, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("invalid bounded host text")
    return value


def _restore(chat: RelationLayer, raw: bytes | None, path: Path) -> None:
    if raw is not None:
        if len(raw) > MAX_STATE:
            raise ValueError("state exceeds bound")
        path.write_bytes(raw)
        chat.load_state(str(path))


def _review(chat, user, draft, response_id=None):
    result = chat.converse(
        user_message=user, reply_text=draft, response_id=response_id, learn_unknown=False, retry_repetition=False
    )
    if not chat.ctx.store.verify() or chat.ctx.store.check_recorded_digests():
        raise ValueError("CGK audit replay failed")
    return result


def dispatch(request: dict, state_dir: Path, *, consent: bool = False) -> dict:
    if type(request) is not dict or request.get("protocol") != PROTOCOL:
        raise ValueError("unsupported bridge protocol")
    op = request.get("op")
    if op not in {"status", "review", "observe"}:
        raise ValueError("unsupported bridge operation")
    fields = (
        {"protocol", "op"}
        | ({"user", "draft"} if op != "status" else set())
        | ({"event_id"} if op == "observe" else set())
    )
    if set(request) != fields:
        raise ValueError("unexpected bridge input")
    base = {
        "protocol": PROTOCOL,
        "cgk_version": __version__,
        "backend": "actual-python-cgk",
        "model_calls": 0,
        "model_tokens": 0,
        "host_owns_generation": True,
    }
    if op == "review":
        user, draft = _check_text(request["user"], 2000), _check_text(request["draft"], 4000)
        result = _review(_chat(), user, draft)
        return {
            **base,
            "status": "reviewed",
            "text": result["text"],
            "state_written": False,
            "audit_verified": True,
            "guidance": "",
        }
    if not consent:
        if op == "observe":
            raise ValueError("persistent observation requires host owner consent")
        return {**base, "status": "disabled", "state_written": False, "observed_turns": 0, "guidance": ""}
    if not state_dir.is_absolute() or state_dir.is_symlink() or state_dir.resolve() != state_dir:
        raise ValueError("private state directory must be an absolute nonredirected path")
    state_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not state_dir.is_dir():
        raise ValueError("invalid private state directory")
    db_path = state_dir / "cgk-dsh.sqlite"
    if db_path.is_symlink() or (db_path.exists() and not db_path.is_file()):
        raise ValueError("invalid private state database")
    if not db_path.exists():
        try:
            fd = os.open(db_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            pass
    if db_path.is_symlink():
        raise ValueError("private database redirected")
    with (
        closing(sqlite3.connect(db_path, timeout=8, isolation_level=None)) as db,
        TemporaryDirectory(dir=state_dir) as tmp,
    ):
        db.execute("PRAGMA synchronous=FULL")
        db.execute("BEGIN IMMEDIATE")
        try:
            db.execute(
                "CREATE TABLE IF NOT EXISTS state (id INTEGER PRIMARY KEY CHECK(id=1), "
                "raw BLOB NOT NULL, sha TEXT NOT NULL)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS observed (id TEXT PRIMARY KEY, digest TEXT NOT NULL)")
            row = db.execute("SELECT raw,sha FROM state WHERE id=1").fetchone()
            if row and _hash(row[0]) != row[1]:
                raise ValueError("state integrity mismatch")
            path = Path(tmp) / "relation.json"
            chat = _chat()
            _restore(chat, row[0] if row else None, path)
            count = db.execute("SELECT COUNT(*) FROM observed").fetchone()[0]
            changed = False
            replayed = False
            if op == "observe":
                user, draft = _check_text(request["user"], 2000), _check_text(request["draft"], 4000)
                event_id = request["event_id"]
                if not isinstance(event_id, str) or not re.fullmatch(r"[a-f0-9]{64}", event_id):
                    raise ValueError("invalid host event identity")
                body_hash = _hash(_encode([user, draft]))
                prior = db.execute("SELECT digest FROM observed WHERE id=?", (event_id,)).fetchone()
                if prior:
                    if prior[0] != body_hash:
                        raise ValueError("host event identity reused with different content")
                    replayed = True
                else:
                    if count >= MAX_RECEIPTS:
                        raise ValueError("bounded observation ledger full; rotate only with owner review")
                    _review(chat, user, draft, response_id="dsh-" + event_id)
                    chat.persist_state(str(path))
                    raw = path.read_bytes()
                    if len(raw) > MAX_STATE:
                        raise ValueError("state exceeds bound")
                    db.execute(
                        "INSERT INTO state VALUES(1,?,?) ON CONFLICT(id) "
                        "DO UPDATE SET raw=excluded.raw,sha=excluded.sha",
                        (raw, _hash(raw)),
                    )
                    db.execute("INSERT INTO observed VALUES(?,?)", (event_id, body_hash))
                    count += 1
                    changed = True
            guidance = _guidance(chat)
            db.execute("COMMIT")
        except BaseException:
            db.execute("ROLLBACK")
            raise
    return {
        **base,
        "status": "ready",
        "observed_turns": count,
        "state_written": changed,
        "duplicate": replayed,
        "guidance": guidance,
        "audit_verified": changed,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="CGK DeepSeek Harness local stdio adapter")
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--consent", action="store_true", help="owner explicitly enables single-user state")
    args = parser.parse_args(argv)
    try:
        raw = sys.stdin.buffer.read(MAX_INPUT + 1)
        if len(raw) > MAX_INPUT:
            raise ValueError("request exceeds bound")
        out = dispatch(json.loads(raw), args.state_dir, consent=args.consent)
        sys.stdout.buffer.write(_encode({"ok": True, **out}) + b"\n")
        return 0
    except (ValueError, TypeError, KeyError, OSError, RuntimeError, sqlite3.Error):
        # Do not log raw user text, local paths, credentials or traceback.
        sys.stdout.buffer.write(
            _encode(
                {
                    "ok": False,
                    "protocol": PROTOCOL,
                    "error": "local CGK bridge rejected or failed; check configuration and state",
                }
            )
            + b"\n"
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
