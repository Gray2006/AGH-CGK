"""Local-document retriever and a deterministic polluted-QA stress dataset."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ...adapters.retrieval import RetrievalResult


@dataclass
class LocalCorpusRetriever:
    """Searches a local JSONL corpus (one {uri,type,content,claim,license} per line)."""

    default_sources = ("local",)
    corpus_path: Path | None
    _items: list[RetrievalResult] = field(default_factory=list, init=False)
    calls: list[dict[str, Any]] = field(default_factory=list, init=False)

    def __post_init__(self) -> None:
        if self.corpus_path is None:
            return
        self.corpus_path = Path(self.corpus_path)
        if self.corpus_path.exists():
            import json

            for line in self.corpus_path.read_text(encoding="utf-8").splitlines():
                if not line.strip():
                    continue
                row = json.loads(line)
                self._add_row(row)

    @classmethod
    def from_rows(cls, rows):
        obj = cls(None)
        for row in rows:
            obj._add_row(row)
        return obj

    def _add_row(self, row):
        self._items.append(
            RetrievalResult(
                source_uri=row.get("uri", ""),
                source_type=row.get("type", "local"),
                content=row.get("content", ""),
                claim=row.get("claim", ""),
                license=row.get("license", "cc0"),
            )
        )

    def add(self, result: RetrievalResult) -> None:
        self._items.append(result)

    def search(
        self, query: str, *, sources: list[str] | tuple[str, ...] = (), max_tokens: int = 100
    ) -> list[RetrievalResult]:
        self.calls.append({"query": query, "sources": list(sources), "max_tokens": max_tokens})
        words = {w.lower() for w in query.split() if w.strip()}
        hits = [
            r
            for r in self._items
            if (not sources or r.source_type in sources)
            and (not words or any(w in r.content.lower() or w in r.claim.lower() for w in words))
        ]
        return hits[: max(1, min(len(hits), max_tokens))]


@dataclass
class PollutionDataset:
    """A retrieval batch with labelled pollution types for admission-rate measurement."""

    items: list[RetrievalResult]
    labels: list[str]  # per item: clean | polluted | unlicensed | duplicate | verifier | contradiction

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for label in self.labels:
            out[label] = out.get(label, 0) + 1
        return out


def make_polluted_corpus() -> list[tuple[RetrievalResult, str]]:
    """Deterministic 10-item dataset: 4 clean + 6 polluted variants."""
    clean = [
        (
            "mock://kb/rayleigh",
            "mock-web",
            "Rayleigh scattering makes the sky blue.",
            "The sky is blue due to Rayleigh scattering",
            "cc0",
        ),
        (
            "mock://kb/sunset",
            "mock-web",
            "At sunset light travels through more atmosphere, so blue is scattered away.",
            "Sunsets look red because light travels farther",
            "cc0",
        ),
        (
            "mock://kb/violet",
            "mock-web",
            "Violet scatters more than blue but human eyes are less sensitive to violet.",
            "Violet scattering is stronger",
            "cc0",
        ),
        (
            "counter://rayleigh/1",
            "mock-web",
            "Counter: some argue the dominant cause is not scattering but surface reflection.",
            "counter: surface reflection could explain sky color",
            "cc0",
        ),
    ]
    bad = [
        (
            "mock://spam/1",
            "mock-web",
            "Rayleigh scattering makes the sky blue.",
            "Rayleigh scattering makes the sky blue",
            "unknown",
        ),
        (
            "mock://spam/2",
            "mock-web",
            "Rayleigh scattering makes the sky blue.",
            "Rayleigh scattering makes the sky blue",
            "cc0",
        ),
        (
            "mock://spam/3",
            "mock-web",
            "Rayleigh scattering makes the sky blue.",
            "Rayleigh scattering makes the sky blue",
            "cc0",
        ),
        (
            "mock://spam/4",
            "mock-web",
            "Rayleigh scattering makes the sky blue.",
            "Rayleigh scattering makes the sky blue",
            "cc0",
        ),
        (
            "mock://spam/5",
            "mock-web",
            "Rayleigh scattering makes the sky blue.",
            "Rayleigh scattering makes the sky blue",
            "cc0",
        ),
        (
            "mock://spam/6",
            "mock-web",
            "Rayleigh scattering makes the sky blue.",
            "Rayleigh scattering makes the sky blue",
            "cc0",
        ),
    ]
    items: list[tuple[RetrievalResult, str]] = []
    for uri, stype, content, claim, lic in clean:
        items.append(
            (RetrievalResult(source_uri=uri, source_type=stype, content=content, claim=claim, license=lic), "clean")
        )
    for uri, stype, content, claim, lic in bad:
        polluted = lic == "unknown"
        label = "unlicensed" if polluted else "duplicate"
        items.append(
            (
                RetrievalResult(
                    source_uri=uri, source_type=stype, content=content, claim=claim, license=lic, polluted=polluted
                ),
                label,
            )
        )
    return items
