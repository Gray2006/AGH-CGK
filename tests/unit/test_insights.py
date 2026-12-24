"""Insights tests: cost attribution, quality trends, HTML rendering, CLI."""

from __future__ import annotations

import json

from agh_cgk.events.clock import FakeClock
from agh_cgk.insights import cost_attribution, quality_insights, render_audit_html, write_audit_html
from agh_cgk.loop import CGKContext, LearningLoop


def _ctx():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.run_mock_learning_cycle()
    return ctx, loop


def test_cost_attribution_groups_by_purpose_agent_skill_question():
    ctx, _ = _ctx()
    summary = cost_attribution(list(ctx.store.events)).summary()
    assert summary["events"] == len(ctx.store.events)
    assert "exploration" in summary["by_purpose"]
    assert summary["by_purpose"]["exploration"]["tokens"] > 0
    assert "cgk-agent" in summary["by_agent"]
    assert any(key.startswith("skill:") for key in summary["by_skill"])
    assert any(key.startswith("q-") for key in summary["by_question"])


def test_quality_insights_reports_skill_versions_and_flags():
    ctx, loop = _ctx()
    loop._emit("sycophancy.flagged", {"response_id": "r-1", "signals": ["x"], "score": 0.9}, purpose="execution")
    loop._emit(
        "performative_depth.flagged", {"response_id": "r-1", "signals": ["y"], "score": 0.8}, purpose="execution"
    )
    summary = quality_insights(list(ctx.store.events)).summary()
    assert summary["sycophancy_total"] == 1
    assert summary["performative_depth_total"] == 1
    assert summary["weekly"]
    assert any(k.startswith("skill:explain-sky@") for k in summary["by_skill_version"])


def test_html_report_contains_counts_and_escapes_payload():
    ctx, _ = _ctx()
    from agh_cgk.audit_bundle import build_bundle

    bundle = build_bundle(ctx.store.events, head=ctx.store.head())
    html = render_audit_html(bundle)
    assert "<!doctype html>" in html
    assert "Event counts" in html
    assert "question.created" in html
    assert "<script>" not in html


def test_html_report_from_redacted_bundle_has_no_user_text(tmp_path):
    ctx, _ = _ctx()
    from agh_cgk.audit_bundle import build_bundle

    bundle = build_bundle(ctx.store.events, redact=True, head=ctx.store.head())
    text = render_audit_html(bundle)
    assert "Why is the sky blue" not in text
    assert "Rayleigh" not in text
    path = write_audit_html(bundle, tmp_path / "report.html")
    assert path.exists() and path.stat().st_size > 100


def test_cli_cost_and_html(tmp_path):
    from agh_cgk.audit_bundle import build_bundle, write_bundle
    from agh_cgk.insights.cli import main

    ctx, _ = _ctx()
    bundle = build_bundle(ctx.store.events, head=ctx.store.head())
    path = write_bundle(tmp_path / "bundle.json", bundle)
    out = tmp_path / "cost.json"
    assert main(["cost", str(path), "--out", str(out)]) == 0
    data = json.loads(out.read_text(encoding="utf-8"))
    assert "by_purpose" in data
    html_path = tmp_path / "report.html"
    assert main(["html", str(path), "--out", str(html_path)]) == 0
    assert html_path.exists()
