"""Bridge dialogue questions to the same budget, evidence and audit path as LearningLoop."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import BudgetVector, sha256_hex
from ..adapters.retrieval import RetrievalResult
from ..loop import CGKContext, LearningLoop
from .curiosity import CuriosityExplorer, CuriosityGap


@dataclass
class DefinitionSearch:
    explorer: CuriosityExplorer
    gap: CuriosityGap
    result: dict[str, Any] = field(default_factory=dict)

    def search(self, query: str, *, sources: list[str] | tuple[str, ...], max_tokens: int) -> list[RetrievalResult]:
        self.result = self.explorer.explore(self.gap, commit=False)
        entry = self.result["entry"]
        if not entry:
            return []
        return [
            RetrievalResult(
                source_uri=entry["source_uri"],
                source_type="dictionary",
                content=entry["definition"],
                claim=query + "：" + entry["definition"],
                license=entry["license"],
            )
        ]


def investigate(ctx: CGKContext, explorer: CuriosityExplorer, gap: CuriosityGap, prefix: str) -> dict[str, Any]:
    search = DefinitionSearch(explorer, gap)
    loop = LearningLoop(ctx, retriever=search, id_prefix=prefix)
    question = f"「{gap.term}」通常指什么？"
    timeout = getattr(explorer.lookup, "timeout_s", None)
    wall_limit = max(10, int(timeout * 1000)) if isinstance(timeout, (int, float)) else None
    qid = loop.create_question(
        trigger="curiosity",
        question=question,
        expected_info_gain=0.6,
        exploration_budget=BudgetVector(compute_units=1, wall_ms=wall_limit or 1000, usd=0.001),
    )
    result = loop.search_and_ingest(
        question_id=qid, query=gap.term, max_tokens=1, max_usd=0.001, sources=["dictionary"], wall_limit_ms=wall_limit
    )
    refs = result.get("evidence", [])
    item = {"question_id": qid, "question": question, "term": gap.term, "evidence_refs": refs}
    if not refs:
        reason = "evidence_rejected" if result["ok"] else "budget_denied"
        if result.get("reason") == "lookup_timeout":
            reason = "lookup_timeout"
        reasons = search.result.get("rejected") or [reason]
        ctx.emit(
            "emotion.lexicon.rejected",
            {"term": gap.term, "reasons": reasons},
            purpose="exploration",
            idempotency_key=f"lex-rejected:{qid}",
        )
        loop.close_question(qid, resolution="abandoned", summary=reasons[0])
        return {**item, "status": reasons[0]}
    entry = search.result["entry"]
    ctx.evidence.verify_entry(refs[0])
    payload = {k: v for k, v in entry.items() if k != "definition"}
    payload.update(definition_hash=sha256_hex(entry["definition"]), evidence_refs=refs)
    ctx.emit("emotion.lexicon.learned", payload, purpose="exploration", idempotency_key=f"lex-learned:{qid}")
    loop.close_question(qid, resolution="answered", summary=payload["definition_hash"])
    explorer.lexicon.add(**entry)
    return {**item, "status": "learned", "entry": entry}
