"""Real web lookup for unknown terms (opt-in; only imported explicitly, never in CI)."""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

Transport = Callable[[str, float], dict[str, Any]]


def wikipedia_transport(url: str, timeout_s: float) -> dict[str, Any]:
    request = urllib.request.Request(url, headers={"User-Agent": "AGH-CGK/0.x (governed cognitive kernel)"})
    with urllib.request.urlopen(request, timeout=timeout_s) as response:
        return json.loads(response.read().decode("utf-8"))


class WebSearchLookup:
    """Look up a term on Wikipedia (zh first, then en); returns licensed summaries."""

    def __init__(self, *, lang: str = "zh", timeout_s: float = 8.0, transport: Transport = wikipedia_transport) -> None:
        self.lang = lang
        self.timeout_s = timeout_s
        self.transport = transport

    def __call__(self, term: str) -> list[dict[str, Any]]:
        url = (
            f"https://{self.lang}.wikipedia.org/api/rest_v1/page/summary/"
            f"{urllib.parse.quote(term.strip().replace(' ', '_'))}"
        )
        try:
            payload = self.transport(url, self.timeout_s)
        except Exception:
            return []
        extract = str(payload.get("extract") or "").strip()
        if not extract:
            return []
        content_url = (payload.get("content_urls", {}) or {}).get("desktop", {}).get("page", "")
        return [
            {
                "term": term,
                "definition": extract[:240],
                "category": "concept",
                "source_uri": content_url or url,
                "license": "cc-by-sa-4.0",
                "confidence": 0.7,
            }
        ]
