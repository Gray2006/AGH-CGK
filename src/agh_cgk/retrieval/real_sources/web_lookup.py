"""Opt-in exact title lookup. No conversation, search engine or arbitrary URLs."""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any
from urllib.parse import quote, urlencode
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ...user_relation.curiosity import safe_topic


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


Transport = Callable[[str, float], dict[str, Any]]


def wikipedia_transport(url: str, timeout_s: float) -> dict[str, Any]:
    request = Request(url, headers={"User-Agent": "AGH-CGK/0.9 (https://github.com/Gray2006/AGH-CGK)"})
    with build_opener(_NoRedirect()).open(request, timeout=timeout_s) as res:
        return json.loads(res.read(65536))


class WebSearchLookup:
    """One Wikipedia title, optionally restricted to an allowlist of public terms."""

    def __init__(
        self,
        *,
        lang: str = "zh",
        timeout_s: float = 8.0,
        transport: Transport = wikipedia_transport,
        allowed_terms: frozenset[str] | None = None,
    ) -> None:
        if not lang.isascii() or not lang.isalpha() or not 2 <= len(lang) <= 12:
            raise ValueError("invalid Wikipedia language")
        self.lang = lang.lower()
        self.timeout_s = timeout_s
        self.transport = transport
        self.allowed_terms = allowed_terms

    def __call__(self, term: str) -> list[dict[str, Any]]:
        if not safe_topic(term) or (self.allowed_terms is not None and term not in self.allowed_terms):
            return []
        params = urlencode(
            {
                "action": "query",
                "format": "json",
                "formatversion": "2",
                "titles": term,
                "redirects": "1",
                "prop": "extracts|pageprops",
                "exintro": "1",
                "explaintext": "1",
                "exchars": "220",
            }
        )
        base = f"https://{self.lang}.wikipedia.org"
        try:
            data = self.transport(base + "/w/api.php?" + params, self.timeout_s)
        except (OSError, ValueError):
            return []
        # Retain compatibility with custom summary transports.
        if data.get("extract") and data.get("type") != "disambiguation":
            return [
                {
                    "term": term,
                    "definition": str(data["extract"])[:240],
                    "category": "concept",
                    "source_uri": data.get("content_urls", {}).get("desktop", {}).get("page")
                    or base + "/wiki/" + quote(term),
                    "license": "cc-by-sa-4.0",
                    "confidence": 0.7,
                }
            ]
        pages = data.get("query", {}).get("pages", [])
        if not pages or "disambiguation" in pages[0].get("pageprops", {}):
            return []
        page = pages[0]
        definition = page.get("extract", "").strip()
        if not definition or page.get("ns") != 0:
            return []
        return [
            {
                "term": term,
                "definition": definition[:240],
                "confidence": 0.65,
                "license": "CC-BY-SA-4.0",
                "source_uri": base + "/wiki/" + quote(page["title"], safe=""),
            }
        ]
