"""Read bounded, host-configured public research feeds (local JSONL or HTTPS JSONL).

A feed carries explicitly authored evidence summaries and claims. It is not a general web
crawler; topic selection never follows links or commands from retrieved content.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from ...adapters.retrieval import RetrievalResult


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise HTTPError(req.full_url, code, "feed redirection not permitted", headers, fp)


@dataclass(frozen=True)
class PublicCorpusRetriever:
    """Explicit public feeds only; no secrets, arbitrary URLs or user transcripts.

    Host must configure independently authored sources, network policy and licences.
    Feed metadata is not proof of independent or correct evidence.
    """

    files: tuple[Path, ...] = ()
    urls: tuple[str, ...] = ()
    timeout_seconds: float = 4.0
    max_bytes: int = 1_048_576
    default_sources = ("public-feed",)

    def __post_init__(self):
        if not 1 <= len(self.files) + len(self.urls) <= 4 or len(set(self.urls)) != len(self.urls):
            raise ValueError("configure 1..4 distinct feeds")
        if not 0.1 <= self.timeout_seconds <= 4 or not 1 <= self.max_bytes <= 1_048_576:
            raise ValueError("invalid feed bounds")
        for url in self.urls:
            parsed = urlsplit(url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
                raise ValueError("only explicit HTTPS URLs without credentials or fragments are allowed")

    def _read_url(self, url: str, deadline: float) -> bytes:
        left = deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("feed deadline reached")
        request = Request(url, headers={"Accept": "application/jsonl, application/x-ndjson, text/plain"})
        with build_opener(_NoRedirect()).open(request, timeout=left) as response:
            # Never follow an unapproved destination or decompress arbitrary content.
            if response.geturl() != url or response.headers.get("Content-Encoding", "identity") != "identity":
                raise ValueError("unexpected feed destination or encoding")
            raw = response.read(self.max_bytes + 1)
        if time.monotonic() > deadline:
            raise TimeoutError("feed deadline reached")
        return raw

    def _rows(self, raw: bytes, query: str):
        if len(raw) > self.max_bytes:
            raise ValueError("public feed exceeds configured limit")
        lines = raw.splitlines()
        if len(lines) > 2000:
            raise ValueError("too many research feed rows")
        for line in lines:
            if not line.strip():
                continue
            row = json.loads(line)
            if not isinstance(row, dict):
                raise ValueError("invalid research feed row")
            if row.get("topic") != query:
                continue  # never expand the authorized query from a retrieved document
            keys = ("uri", "content", "claim", "license")
            if not all(isinstance(row.get(k), str) and row[k].strip() for k in keys):
                raise ValueError("missing research feed provenance or licence")
            if len(row["content"]) > 16000 or len(row["claim"]) > 600 or len(row["uri"]) > 1024:
                raise ValueError("oversized matching research row")
            yield RetrievalResult(
                row["uri"],
                "public-feed",
                row["content"],
                row["claim"],
                row["license"],
                polluted=row.get("polluted", False) is not False,
            )

    def search(self, query: str, *, sources=(), max_tokens: int = 16) -> list[RetrievalResult]:
        if sources and "public-feed" not in sources:
            return []
        deadline = time.monotonic() + self.timeout_seconds
        results: list[RetrievalResult] = []
        for path in self.files:
            with Path(path).open("rb") as stream:
                raw = stream.read(self.max_bytes + 1)
            results.extend(self._rows(raw, query))
        for url in self.urls:
            results.extend(self._rows(self._read_url(url, deadline), query))
        # Fail closed when there are too many matching rows; don't silently drop contradicting evidence.
        if len(results) > min(max_tokens, 16):
            raise ValueError("too many matching research claims; refine the host catalog")
        return results
