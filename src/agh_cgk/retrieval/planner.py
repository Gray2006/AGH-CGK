"""Search plan construction with explicit cost bound and expected gain."""

from __future__ import annotations

from dataclasses import dataclass

from ..adapters.agh_adapter import BudgetVector, sha256_hex


@dataclass(frozen=True)
class RetrievalPlan:
    search_id: str
    question_id: str
    queries: tuple[str, ...]
    sources: tuple[str, ...]
    expected_gain: float
    estimate: BudgetVector
    max_tokens: int

    def plan_hash(self) -> str:
        return sha256_hex(
            {
                "search_id": self.search_id,
                "question_id": self.question_id,
                "queries": list(self.queries),
                "sources": list(self.sources),
                "expected_gain": self.expected_gain,
                "estimate": self.estimate.model_dump(),
                "max_tokens": self.max_tokens,
            }
        )


@dataclass
class RetrievalPlanner:
    sources: tuple[str, ...] = ("mock-web", "mock-local")

    def plan(
        self,
        *,
        search_id: str,
        question_id: str,
        query: str,
        max_tokens: int,
        max_usd: float,
        expected_gain: float,
        sources: list[str] | None = None,
    ) -> RetrievalPlan:
        if max_tokens <= 0:
            raise ValueError("max_tokens must be positive")
        if max_usd < 0:
            raise ValueError("max_usd must be non-negative")
        if not 0.0 <= expected_gain <= 1.0:
            raise ValueError("expected_gain must be within [0, 1]")
        chosen = tuple(sources) if sources else self.sources
        if not chosen:
            raise ValueError("at least one source is required")
        estimate = BudgetVector(compute_units=float(max_tokens), wall_ms=len(query.split()) * 10, usd=float(max_usd))
        return RetrievalPlan(
            search_id=search_id,
            question_id=question_id,
            queries=(query.strip(),),
            sources=chosen,
            expected_gain=float(expected_gain),
            estimate=estimate,
            max_tokens=int(max_tokens),
        )


def make_plan(
    *,
    search_id: str,
    question_id: str,
    query: str,
    max_tokens: int,
    max_usd: float,
    expected_gain: float,
    sources: list[str] | None = None,
) -> RetrievalPlan:
    return RetrievalPlanner().plan(
        search_id=search_id,
        question_id=question_id,
        query=query,
        max_tokens=max_tokens,
        max_usd=max_usd,
        expected_gain=expected_gain,
        sources=sources,
    )
