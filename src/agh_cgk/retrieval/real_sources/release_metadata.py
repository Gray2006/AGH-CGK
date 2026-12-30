"""Opt-in official release metadata network boundary. No model or code execution."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = "https://github.com/Gray2006/AGH-CGK"
RELEASE_API = "https://api.github.com/repos/Gray2006/AGH-CGK/releases/latest"
MAX_RELEASE_BYTES = 128 * 1024
VERSION = re.compile(r"(?:v)?(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\Z")


def _version(value: str) -> tuple[int, int, int]:
    matches = VERSION.fullmatch(value) if isinstance(value, str) else None
    if not matches:
        raise ValueError("only formal x.y.z versions are supported")
    return tuple(map(int, matches.groups()))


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
