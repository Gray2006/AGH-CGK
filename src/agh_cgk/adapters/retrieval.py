"""Mock retriever: offline, deterministic, no network."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class RetrievalResult:
    source_uri: str
    source_type: str
    content: str
    claim: str
    license: str = "cc0"
    polluted: bool = False


class Retriever(Protocol):
    def search(self, query: str, *, sources: list[str] | tuple[str, ...], max_tokens: int) -> list[RetrievalResult]: ...


@dataclass
class MockRetriever:
    corpus: list[RetrievalResult] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list, init=False)

    def add(self, result: RetrievalResult) -> None:
        self.corpus.append(result)

    def search(
        self, query: str, *, sources: list[str] | tuple[str, ...] = (), max_tokens: int = 100
    ) -> list[RetrievalResult]:
        self.calls.append({"query": query, "sources": list(sources), "max_tokens": max_tokens})
        words = {w.lower() for w in query.split() if w.strip()}
        hits = [
            r
            for r in self.corpus
            if (not sources or r.source_type in sources)
            and (not words or any(w in r.content.lower() or w in r.claim.lower() for w in words))
        ]
        return hits[: max(1, min(len(hits), max_tokens))]
