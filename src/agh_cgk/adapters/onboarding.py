"""Private integration onboarding and opt-in, check-only release notifications.

No chat/model requests, self-installation or third-party bridge permissions.
The host owns the authorized private recipient and acknowledges delivery.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import time
from collections.abc import Callable, Mapping
from contextlib import closing
from pathlib import Path
from typing import Any
from urllib.request import HTTPRedirectHandler, Request, build_opener

from agh_cgk import __version__

ROOT = "https://github.com/Gray2006/AGH-CGK"
RELEASE_API = "https://api.github.com/repos/Gray2006/AGH-CGK/releases/latest"
MAX_RELEASE_BYTES = 128 * 1024
CHECK_INTERVAL = 86400
VERSION = re.compile(r"(?:v)?(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\Z")
SECTIONS = {
    "接入与功能": (
        "AGH-CGK 是独立认知内核，不是模型本身。能辅助风格与长期学习、任务证据记忆、探索、验证和治理；"
        "具体功能以宿主实际接入的能力为准。"
    ),
    "首次使用": (
        "先确认真实内核已加载，再从普通对话或任务开始。DSH 私有 profile 可用 cgk_status；"
        "status: disabled 表示学习关闭，不代表安装失败。"
    ),
    "学习与隐私": (
        "长期学习默认关闭。仅在单人私有 profile 获得本人同意后启用，独立保存本地状态。"
        "群聊、多用户和混合 profile 禁用观察，不共享偏好或状态目录。"
    ),
    "安全与权限": (
        "不要关闭或绕过宿主及桥接白名单。不要输入密钥或敏感资料；"
        "不要把工具得分、模拟情绪、学习回执当成真实情感或质量保证。CGK 不自动接管模型或发送外部消息。"
    ),
    "更新与回滚": (
        "更新检查是可选的；只报告官方正式版本，不自动下载、安装、执行代码或改写用户数据。"
        "升级前备份状态，按官方发布页核对兼容性与校验值，原版本和数据可独立保留。"
    ),
    "完整手册": (
        f"零基础指南：{ROOT}/blob/main/docs/beginner-guide.md\n"
        f"DSH 接入：{ROOT}/tree/main/integrations/dsh\n官方发布：{ROOT}/releases"
    ),
}


def _version(value: str) -> tuple[int, int, int]:
    matches = VERSION.fullmatch(value) if isinstance(value, str) else None
    if not matches:
        raise ValueError("only formal x.y.z versions are supported")
    return tuple(map(int, matches.groups()))


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _digest(value: Any) -> str:
    return hashlib.sha256(_json(value).encode()).hexdigest()


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def official_latest() -> dict[str, str]:
    """Fetch only bounded official formal release metadata; never execute it."""
    req = Request(RELEASE_API, headers={"Accept": "application/vnd.github+json", "User-Agent": "AGH-CGK-update-check"})
    with build_opener(_NoRedirect()).open(req, timeout=5) as response:
        data = response.read(MAX_RELEASE_BYTES + 1)
    if len(data) > MAX_RELEASE_BYTES:
        raise ValueError("release metadata exceeds bound")
    return validate_release(json.loads(data))


def validate_release(data: Mapping) -> dict[str, str]:
    if not isinstance(data, Mapping) or data.get("draft") is not False or data.get("prerelease") is not False:
        raise ValueError("not an official formal release")
    tag = data.get("tag_name")
    version = ".".join(map(str, _version(tag)))
    if tag != "v" + version or data.get("html_url") != f"{ROOT}/releases/tag/{tag}":
        raise ValueError("unexpected release identity")
    return {"version": version, "url": data["html_url"]}


def _open(directory: Path) -> sqlite3.Connection:
    if not directory.is_absolute() or directory.is_symlink() or directory.resolve() != directory:
        raise ValueError("notice directory must be an absolute private nonredirected path")
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / "cgk-onboarding.sqlite"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("invalid onboarding receipt file")
    if not path.exists():
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            pass
    db = sqlite3.connect(path, timeout=5)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("CREATE TABLE IF NOT EXISTS receipt (id INTEGER PRIMARY KEY CHECK(id=1), state TEXT NOT NULL)")
    db.commit()
    return db


def deliver_private_guide(
    directory: Path,
    deliver: Callable[[dict], bool],
    *,
    connected: bool,
    private: bool,
    installed: str = __version__,
    sections: Mapping[str, str] = SECTIONS,
    check_updates: bool = False,
    fetch: Callable = official_latest,
    now: Callable = time.time,
) -> dict:
    """Call only after a real integration handshake and explicit private opt-in.

    `deliver` returns True only when accepted by the authorized destination.
    A stable notice_id lets external transports deduplicate crash/retry. Local
    receipts preserve only documentation hashes and release identity, not chat.
    """
    if connected is not True or private is not True:
        return {"status": "disabled", "delivered": False}
    installed_key = _version(installed)
    installed = ".".join(map(str, installed_key))
    if not 1 <= len(sections) <= 32 or any(
        not isinstance(k, str) or not 1 <= len(k) <= 100 or not isinstance(v, str) or not 1 <= len(v) <= 4000
        for k, v in sections.items()
    ):
        raise ValueError("invalid bounded manual")
    hashes = {k: _digest(v) for k, v in sections.items()}
    with closing(_open(directory)) as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT state FROM receipt WHERE id=1").fetchone()
        state = json.loads(row[0]) if row else {}
        old = state.get("installed")
        if old is not None and _version(old) > installed_key:
            db.rollback()
            return {"status": "older_runtime", "delivered": False}
        clock = int(now())
        update = None
        update_error = False
        last_check = state.get("last_check", 0)
        if check_updates and (not last_check or clock - last_check >= CHECK_INTERVAL):
            try:
                current = fetch()
                # Callback is for explicit integration testing; revalidate even here.
                ver = ".".join(map(str, _version(current["version"])))
                if current["url"] != f"{ROOT}/releases/tag/v{ver}":
                    raise ValueError("unexpected release URL")
                state["last_check"] = clock
                if _version(ver) > installed_key and _version(ver) > _version(state.get("announced", "0.0.0")):
                    update = {"version": ver, "url": current["url"]}
            except (OSError, ValueError, TypeError, KeyError):
                # Bounded retries; do not make integration depend on network availability.
                state["last_check"] = clock
                update_error = True
        changed = {k: v for k, v in sections.items() if not old or state.get("sections", {}).get(k) != hashes[k]}
        removed = sorted(set(state.get("sections", {})) - set(hashes))
        if not old or old != installed or changed or removed or update:
            notice = {
                "schema": "agh-cgk.onboarding/1",
                "kind": "welcome" if old is None else "incremental",
                "installed": installed,
                "previous": old,
                "sections": changed,
                "removed": removed,
                "available_update": update,
                "auto_install": False,
            }
            notice["notice_id"] = _digest(notice)
            if deliver(notice) is not True:
                db.rollback()
                return {"status": "delivery_unconfirmed", "delivered": False, "notice_id": notice["notice_id"]}
            state.update(installed=installed, sections=hashes)
            if update:
                state["announced"] = update["version"]
            result = {"status": notice["kind"], "delivered": True, "notice_id": notice["notice_id"]}
        else:
            result = {"status": "unchanged", "delivered": False}
        db.execute("INSERT OR REPLACE INTO receipt(id,state) VALUES(1,?)", (_json(state),))
        db.commit()
        return {**result, "update_check_failed": update_error}


def _local_delivery(notice: dict) -> bool:
    title = "首次接入使用说明与须知" if notice["kind"] == "welcome" else "CGK 增量使用说明"
    lines = [f"【CGK {notice['installed']} · {title}】"]
    for key, value in notice["sections"].items():
        lines.append(f"{key}：{value}")
    if notice["removed"]:
        lines.append("已移除旧说明：" + "、".join(notice["removed"]))
    if notice["available_update"]:
        update = notice["available_update"]
        lines.append(f"发现正式更新 v{update['version']}：{update['url']}（仅提示，未安装）")
    sys.stderr.buffer.write(("\n".join(lines) + "\n").encode("utf-8"))
    sys.stderr.buffer.flush()
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(description="CGK private host onboarding after verified handshake")
    parser.add_argument("--notice-dir", required=True, type=Path)
    parser.add_argument("--private-local", action="store_true")
    parser.add_argument("--check-updates", action="store_true")
    opts = parser.parse_args(argv)
    try:
        result = deliver_private_guide(
            opts.notice_dir,
            _local_delivery,
            connected=True,
            private=opts.private_local,
            check_updates=opts.check_updates,
        )
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, RuntimeError):
        sys.stderr.buffer.write(b"CGK onboarding unavailable; check private notice directory.\n")
        return 2
    sys.stdout.buffer.write((_json(result) + "\n").encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
