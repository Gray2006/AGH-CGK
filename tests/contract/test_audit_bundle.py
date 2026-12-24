"""Audit bundle v2: schema, parser, redaction and anchoring."""

from __future__ import annotations

from agh_cgk.audit_bundle import (
    BUNDLE_JSON_SCHEMA,
    anchor_hash,
    attach_anchor,
    build_bundle,
    write_bundle,
)
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop


def _events():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.run_mock_learning_cycle()
    return ctx


def test_bundle_has_schema_version_and_verifiable_head():
    ctx = _events()
    bundle = build_bundle(ctx.store.events, head=ctx.store.head())
    assert bundle["bundle_schema"] == "agh-cgk-audit-bundle/2.0"
    assert bundle["bundle_version"] == "2.0"
    assert bundle["event_count"] == len(ctx.store.events)
    assert len(bundle["head"]) == 64
    assert len(bundle["state_digest"]) == 64
    assert bundle["redacted"] is False


def test_redacted_bundle_leaks_no_payload_text():
    ctx = _events()
    bundle = build_bundle(ctx.store.events, redact=True, head=ctx.store.head())
    text = str(bundle)
    assert "Why is the sky blue" not in text
    assert "Rayleigh" not in text
    assert bundle["events"][0]["payload"] == {"redacted": True}
    assert bundle["state_digest"] == ""


def test_bundle_schema_lists_required_fields():
    required = set(BUNDLE_JSON_SCHEMA["required"])
    assert {"bundle_schema", "bundle_version", "redacted", "events", "anchors"} <= required
    assert BUNDLE_JSON_SCHEMA["properties"]["events"]["items"]["required"]


def test_external_anchor_is_attached_and_hash_is_deterministic():
    ctx = _events()
    bundle = build_bundle(ctx.store.events, head=ctx.store.head())
    anchored = attach_anchor(bundle, witness="tsa.example")
    assert anchored["anchors"][0]["method"] == "local-merkle"
    assert anchored["anchors"][0]["bundle_hash"] == anchor_hash(bundle)
    again = attach_anchor(bundle, witness="tsa.example")
    assert again["anchors"][0]["bundle_hash"] == anchored["anchors"][0]["bundle_hash"]
    assert anchor_hash(bundle) == anchor_hash(dict(bundle))


def test_bundle_export_writes_parseable_json(tmp_path):
    import json

    ctx = _events()
    bundle = build_bundle(ctx.store.events, head=ctx.store.head())
    path = write_bundle(tmp_path / "bundle.json", bundle)
    parsed = json.loads(path.read_text(encoding="utf-8"))
    assert parsed["bundle_schema"] == "agh-cgk-audit-bundle/2.0"
    assert isinstance(parsed["events"], list) and parsed["events"]
    assert parsed["events"][0]["event_type"]
