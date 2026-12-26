"""P0 real-run baseline: run both closed loops against a real LLM (opt-in)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agh.contracts import BudgetVector  # noqa: E402

from agh_cgk.adapters.llm_real import RealLLM  # noqa: E402
from agh_cgk.events.clock import SystemClock  # noqa: E402
from agh_cgk.loop import CGKContext, LearningLoop  # noqa: E402
from agh_cgk.relation import RelationLayer  # noqa: E402
from agh_cgk.skills import DiversityGate  # noqa: E402


def _new_context() -> tuple[CGKContext, LearningLoop]:
    # Real runs use a larger demo budget so several real calls fit under every
    # purpose cap; caps stay frozen at the default shares (no self top-up).
    budget = BudgetVector(compute_units=100_000, wall_ms=600_000, usd=20.0)
    ctx = CGKContext(clock=SystemClock(), budget=budget)
    ctx.llm = RealLLM.from_env(os.environ)
    return ctx, LearningLoop(ctx)


def _relation_cycle(ctx: CGKContext, loop: LearningLoop) -> dict:
    ctx.llm_purpose = "rendering"
    qid = loop.create_question(
        trigger="curiosity",
        question="What makes a reply feel natural?",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=300, wall_ms=30000, usd=0.5),
    )
    from agh_cgk.adapters.retrieval import RetrievalResult

    loop.retriever.add(
        RetrievalResult(
            source_uri="mock://kb/natural",
            source_type="mock-web",
            content="direct answers help",
            claim="direct answers help",
        )
    )
    found = loop.search_and_ingest(question_id=qid, query="direct answers", max_tokens=10, max_usd=0.01)
    relation = RelationLayer(ctx)
    persona = relation.update_persona(
        attribute="likes_direct",
        value="direct",
        evidence_refs=found["evidence"],
        confidence=0.8,
    )
    outreach = relation.proactive_outreach(
        trigger_type="unstated_intent",
        evidence_refs=found["evidence"],
        urgency=0.6,
        reach_budget_ref="lease-reach",
    )
    llm_res = ctx.call_llm(
        "Write one concise, natural, non-sycophantic answer about why the sky is blue.",
        max_tokens=256,
        operation="render",
        task_type="render",
        idempotency_key="relation-render",
    )
    rendered = relation.render(
        semantic_content=llm_res["text"],
        emotion_label="calm",
        style="concise",
    )
    flags = relation.audit_style(rendered["response_id"], llm_res["text"])
    report = DiversityGate().check(llm_res["text"])
    ctx.llm_purpose = "execution"
    return {
        "question_id": qid,
        "persona_version": persona["version"],
        "proactive": outreach["decision"],
        "rendered_boundary_ok": rendered["boundary_check"],
        "style_flags": flags,
        "diversity": report.to_dict(),
        "diversity_passed": report.passed,
        "llm_text": llm_res["text"][:240],
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--out", default=str(ROOT / "docs" / "reports"))
    args = parser.parse_args()
    os.environ.setdefault("CGK_REAL_LLM", "1")
    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []
    for i in range(args.runs):
        ctx, loop = _new_context()
        audit_path = out_dir / f"real_run_{i + 1}.json"
        redacted_path = out_dir / f"real_run_{i + 1}.redacted.json"
        run_ok = False
        error = ""
        learning: dict = {}
        relation_res: dict = {}
        try:
            from agh_cgk.adapters.retrieval import RetrievalResult

            claim = "The sky is blue due to Rayleigh scattering"
            loop.retriever.add(
                RetrievalResult(
                    source_uri="mock://kb/demo-sky",
                    source_type="mock-web",
                    content=claim,
                    claim=claim,
                )
            )
            learning = loop.run_learning_cycle(
                question="Why is the sky blue?",
                query="sky blue Rayleigh scattering",
                claim=claim,
                use_llm=True,
            )
            run_ok = bool(learning.get("ok"))
        except Exception as exc:  # network/provider failure must not stop the whole report
            error = f"{type(exc).__name__}: {exc}"[:300]
        ctx.store.export(audit_path, redact=False)
        ctx.store.export(redacted_path, redact=True)
        if run_ok:
            try:
                relation_res = _relation_cycle(ctx, loop)
            except Exception as exc:
                error = (error + " | relation: " + f"{type(exc).__name__}: {exc}")[:300]
        usage = ctx.llm.total_tokens() if ctx.llm is not None else {}
        calibrations = [e.payload for e in ctx.store.events if e.event_type == "budget.calibration"]
        deviations = sorted(abs(c["deviation"]) for c in calibrations)
        median_dev = deviations[len(deviations) // 2] if deviations else 0.0
        results.append(
            {
                "run": i + 1,
                "ok": run_ok,
                "error": error,
                "learning": learning,
                "relation": relation_res,
                "usage": usage,
                "calibration": {"count": len(calibrations), "median_abs_deviation": round(median_dev, 4)},
                "estimator": ctx.estimator.diagnostics(),
                "events": len(ctx.store.events),
                "replay_mismatches": ctx.store.check_recorded_digests(),
                "audit": str(audit_path),
                "audit_redacted": str(redacted_path),
            }
        )
        print(f"run {i + 1}: ok={run_ok} events={len(ctx.store.events)} tokens={usage} error={error[:80]}")
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "backend": os.environ.get("CGK_LLM_BACKEND", "deepseek"),
        "model": os.environ.get("CGK_LLM_MODEL", ""),
        "runs": results,
    }
    report_path = out_dir / "real_run_report.json"
    report_path.write_text(json.dumps(summary, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    print("report:", report_path)
    ok_runs = sum(1 for r in results if r.get("ok"))
    print(f"successful runs: {ok_runs}/{len(results)}")
    return 0 if ok_runs == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
