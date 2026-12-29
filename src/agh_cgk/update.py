"""Opt-in release checks and side-by-side upgrades; never mutate a running installation."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from dataclasses import asdict, dataclass
from importlib.metadata import version
from pathlib import Path
from typing import Any

REPO = "https://github.com/Gray2006/AGH-CGK"
MAX_STATE = 32 * 1024 * 1024
TAG = re.compile(r"v(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\Z")


class UpdateError(RuntimeError):
    """The check or staging failed; the original installation was not changed."""


def _parts(tag: str) -> tuple[int, ...]:
    match = TAG.fullmatch(tag)
    if not match:
        raise UpdateError("仅支持正式 x.y.z 版本")
    return tuple(map(int, match.groups()))


def _fetch_release() -> dict[str, Any]:
    from .retrieval.real_sources.release_metadata import ReleaseFetchError, fetch_release

    try:
        return fetch_release()
    except ReleaseFetchError as exc:
        raise UpdateError(str(exc)) from exc


@dataclass(frozen=True)
class ReleaseCheck:
    current: str
    latest: str
    status: str
    url: str
    notes: str


def check_for_updates(*, current: str | None = None) -> ReleaseCheck:
    """Explicit, read-only host API. No model calls, installs or remote code execution."""
    current = current or version("agh-cgk")
    installed = _parts("v" + current)
    payload = _fetch_release()
    tag = payload.get("tag_name")
    if (
        not isinstance(tag, str)
        or payload.get("draft") is not False
        or payload.get("prerelease") is not False
        or payload.get("html_url") != f"{REPO}/releases/tag/{tag}"
    ):
        raise UpdateError("发布信息不是核实的正式 CGK 版本")
    offered = _parts(tag)
    status = "available" if offered > installed else "current" if offered == installed else "ahead"
    # Release descriptions are untrusted presentation data, not commands.
    notes = payload.get("body")
    notes = "".join(c for c in notes[:16000] if c.isprintable() or c in "\n\t") if isinstance(notes, str) else ""
    return ReleaseCheck(current, tag, status, f"{REPO}/releases/tag/{tag}", notes)


def _run(args: list[str], cwd: Path, timeout: int = 180) -> str:
    env = dict(os.environ)
    for name in (
        "OPENAI_API_KEY",
        "DEEPSEEK_API_KEY",
        "OPEN_DESIGN_API_KEY",
        "OLLAMA_API_KEY",
        "PYTHONPATH",
        "PYTHONHOME",
        "VIRTUAL_ENV",
        "PIP_TARGET",
        "PIP_PREFIX",
        "PIP_ROOT",
        "PIP_USER",
    ):
        env.pop(name, None)
    if custom_key := env.get("CGK_LLM_API_KEY_ENV"):
        env.pop(custom_key, None)
    env.update(PYTHONIOENCODING="utf-8", PYTHONUTF8="1", CGK_REAL_LLM="0")
    try:
        result = subprocess.run(
            args,
            cwd=cwd,
            check=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            encoding="utf-8",
            errors="replace",
            env=env,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        # Never display subprocess output, which can contain user environment details.
        raise UpdateError(f"阶段失败：{Path(args[0]).name}，当前安装未改变") from exc
    return result.stdout.strip()


def _hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def _copy_state(source: Path, destination: Path) -> str:
    if source.is_symlink() or not source.is_file() or source.stat().st_size > MAX_STATE:
        raise UpdateError("状态文件不存在、不是普通文件或过大")
    with source.open("rb") as inp, destination.open("xb") as out:
        shutil.copyfileobj(inp, out)
    digest = _hash(destination)
    if digest != _hash(source):
        raise UpdateError("状态发生变化；请关闭旧会话后重试")
    return digest


def _copy_database(source: Path, destination: Path) -> str:
    if source.is_symlink() or not source.is_file():
        raise UpdateError("数据库不存在或不是普通文件")
    try:
        # The online backup includes committed WAL contents, without changing the source.
        deadline = time.monotonic() + 30

        def progress(status, remaining, total):
            if time.monotonic() >= deadline:
                raise UpdateError("数据库备份超时，请先关闭旧服务")

        with (
            closing(sqlite3.connect(source.absolute().as_uri() + "?mode=ro", uri=True, timeout=5)) as old,
            closing(sqlite3.connect(destination, timeout=5)) as new,
        ):
            old.backup(new, pages=128, progress=progress)
            if new.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
                raise UpdateError("数据库完整性检查失败")
    except sqlite3.Error as exc:
        raise UpdateError("无法备份数据库") from exc
    return _hash(destination)


def stage_update(
    tag: str, destination: Path, *, state: Path | None = None, database: Path | None = None
) -> dict[str, Any]:
    """Build a verified, separate environment. Explicit caller approval is required.

    Old code, virtual environment and state are never replaced. The caller chooses
    whether to start the new checkout after inspecting the receipt.
    """
    _parts(tag)
    check = check_for_updates()
    if check.status != "available" or check.latest != tag:
        raise UpdateError("仅允许明确选择当前最新、且高于已安装版本的正式发布")
    destination = destination.absolute()
    if destination.exists() or destination.is_symlink() or not destination.parent.is_dir():
        raise UpdateError("目标必须是新目录，且父目录已存在")
    destination.mkdir(mode=0o700, exist_ok=False)
    receipt: dict[str, Any] = {"status": "incomplete", "tag": tag, "previous": check.current}
    receipt_path = destination / "update-receipt.json"
    try:
        receipt_path.write_text(json.dumps(receipt), encoding="utf-8")
        checkout = destination / "AGH-CGK"
        _run(["git", "clone", "--depth", "1", "--branch", tag, REPO + ".git", str(checkout)], destination)
        commit = _run(["git", "rev-parse", "HEAD"], checkout)
        if (
            not re.fullmatch(r"[a-f0-9]{40}", commit)
            or _run(["git", "rev-parse", f"refs/tags/{tag}^{{commit}}"], checkout) != commit
        ):
            raise UpdateError("检出的代码与所选标签不一致")
        receipt["commit"] = commit
        _run([sys.executable, "-m", "venv", ".venv"], checkout)
        python = checkout / ".venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
        _run([str(python), "-m", "pip", "--isolated", "install", "."], checkout, timeout=600)
        _run([str(python), "-m", "pip", "--isolated", "check"], checkout)
        actual = _run([str(python), "-c", "from importlib.metadata import version;print(version('agh-cgk'))"], checkout)
        if actual != tag[1:]:
            raise UpdateError("新环境的安装版本与标签不一致")
        demo = _run([str(python), "examples/adaptive_chat.py"], checkout)
        if "签名验证 True" not in demo:
            raise UpdateError("新版本离线演示未通过")
        if state is not None or database is not None:
            data = destination / "private-state"
            data.mkdir(mode=0o700)
            if state is not None:
                copied = data / "dialogue.json"
                receipt["state_sha256"] = _copy_state(state, copied)
                _run(
                    [
                        str(python),
                        "-c",
                        "import sys;from agh_cgk.loop import CGKContext;"
                        "from agh_cgk.relation import RelationLayer;"
                        "assert RelationLayer(CGKContext()).load_state(sys.argv[1])['loaded']",
                        str(copied),
                    ],
                    checkout,
                )
            if database is not None:
                receipt["database_sha256"] = _copy_database(database, data / "skills.sqlite")
        receipt["status"] = "ready"
        receipt["python"] = str(python)
    except Exception:
        receipt["status"] = "failed"
        raise
    finally:
        receipt_path.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
    return receipt


def main() -> None:
    parser = argparse.ArgumentParser(description="CGK 正式版本检测与并行升级 (不自动替换旧版本)")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("check", help="只检测，绝不安装")
    stage = sub.add_parser("stage", help="明确选择正式版本，新建独立环境并进行检查")
    stage.add_argument("--tag", required=True)
    stage.add_argument("--destination", required=True, type=Path)
    stage.add_argument("--state", type=Path, help="可选：已关闭的旧对话状态文件")
    stage.add_argument("--database", type=Path, help="可选：SQLite 数据库备份，仅检查数据库完整性")
    args = parser.parse_args()
    try:
        if args.action == "check":
            result = asdict(check_for_updates())
        else:
            result = stage_update(args.tag, args.destination, state=args.state, database=args.database)
    except (OSError, UpdateError) as exc:
        parser.exit(2, f"CGK 更新：{exc}\n")
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
