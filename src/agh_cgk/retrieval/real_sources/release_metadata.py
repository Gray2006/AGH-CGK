"""Explicit, read-only transport for official CGK release metadata."""

from __future__ import annotations

import json
import urllib.request
from typing import Any

LATEST = "https://api.github.com/repos/Gray2006/AGH-CGK/releases/latest"
MAX_RESPONSE = 512 * 1024


class ReleaseFetchError(RuntimeError):
    pass


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ReleaseFetchError("拒绝重定向的发布查询")


def fetch_release() -> dict[str, Any]:
    req = urllib.request.Request(
        LATEST, headers={"Accept": "application/vnd.github+json", "User-Agent": "AGH-CGK-update-check"}
    )
    try:
        with urllib.request.build_opener(_NoRedirect()).open(req, timeout=5) as response:
            data = response.read(MAX_RESPONSE + 1)
        if len(data) > MAX_RESPONSE:
            raise ReleaseFetchError("发布信息超出大小上限")
        payload = json.loads(data)
    except (OSError, ValueError) as exc:
        raise ReleaseFetchError("无法核实正式版本，请稍后重试") from exc
    if not isinstance(payload, dict):
        raise ReleaseFetchError("无法识别发布信息")
    return payload
