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


INSTALLED_PREVIEW = re.compile(
    r"(?:v)?(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})\.(0|[1-9][0-9]{0,5})"
    r"(?:(a|b|rc)(0|[1-9][0-9]{0,5})|-(alpha|beta|rc)\.(0|[1-9][0-9]{0,5}))\Z"
)


def _version(value: str) -> tuple[int, int, int]:
    matches = VERSION.fullmatch(value) if isinstance(value, str) else None
    if not matches:
        raise ValueError("only formal x.y.z versions are supported")
    return tuple(map(int, matches.groups()))


def _installed_version(value: str) -> tuple[int, int, int, int, int]:
    """Order installed formal or explicitly labeled preview versions.

    The official update metadata parser remains formal x.y.z only.
    """
    try:
        return (*_version(value), 3, 0)
    except ValueError:
        matches = INSTALLED_PREVIEW.fullmatch(value) if isinstance(value, str) else None
        if not matches:
            raise ValueError("invalid installed formal or preview version") from None
        x, y, z, short, n, full, m = matches.groups()
        stage = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "rc": 2}[short or full]
        return (int(x), int(y), int(z), stage, int(n if n is not None else m))


def _canonical_installed(value: str) -> str:
    x, y, z, stage, n = _installed_version(value)
    base = f"{x}.{y}.{z}"
    return base if stage == 3 else base + ("a", "b", "rc")[stage] + str(n)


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
