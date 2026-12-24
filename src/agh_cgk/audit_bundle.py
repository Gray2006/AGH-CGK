"""Audit bundle schema v2: machine-parseable export with optional external anchoring."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .events.models import CognitiveEvent
from .events.replay import reduce_events, state_digest

BUNDLE_SCHEMA_VERSION = "2.0"


def build_bundle(
    events: list[CognitiveEvent] | tuple[CognitiveEvent, ...], *, redact: bool = False, head: str = ""
) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    for event in events:
        item = event.model_dump(mode="json")
        if redact:
            item["payload"] = {"redacted": True}
            prov = item.get("provenance") or {}
            item["provenance"] = {
                "signer": prov.get("signer", ""),
                "signature": "redacted",
                "source_hash": prov.get("source_hash", ""),
            }
        items.append(item)
    state = reduce_events(list(events)) if not redact else {}
    return {
        "bundle_schema": "agh-cgk-audit-bundle/2.0",
        "bundle_version": BUNDLE_SCHEMA_VERSION,
        "redacted": bool(redact),
        "generated_at": datetime.now(UTC).isoformat(),
        "head": head,
        "event_count": len(items),
        "state_digest": state_digest(state) if state else "",
        "events": items,
        "anchors": [],
    }


def write_bundle(path: str | Path, bundle: dict[str, Any]) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    return target


def anchor_hash(bundle: dict[str, Any]) -> str:
    body = {k: v for k, v in bundle.items() if k != "anchors"}
    return hashlib.sha256(
        json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    ).hexdigest()


def attach_anchor(bundle: dict[str, Any], *, method: str = "local-merkle", witness: str = "") -> dict[str, Any]:
    """Attach an external anchor record (timestamp/rfc3161/chain). Local prototype by default."""
    anchor = {
        "method": method,
        "witness": witness,
        "bundle_hash": anchor_hash(bundle),
        "anchored_at": datetime.now(UTC).isoformat(),
    }
    out = dict(bundle)
    out["anchors"] = [*bundle.get("anchors", []), anchor]
    return out


BUNDLE_JSON_SCHEMA: dict[str, Any] = {
    "$schema": "http://json-schema.org/draft-07/schema#",
    "title": "AGH-CGK Audit Bundle",
    "type": "object",
    "required": ["bundle_schema", "bundle_version", "redacted", "events", "anchors"],
    "properties": {
        "bundle_schema": {"const": "agh-cgk-audit-bundle/2.0"},
        "bundle_version": {"type": "string"},
        "redacted": {"type": "boolean"},
        "generated_at": {"type": "string"},
        "head": {"type": "string"},
        "event_count": {"type": "integer", "minimum": 0},
        "state_digest": {"type": "string"},
        "events": {
            "type": "array",
            "items": {"type": "object", "required": ["event_id", "event_type", "schema_version", "purpose"]},
        },
        "anchors": {"type": "array", "items": {"type": "object", "required": ["method", "bundle_hash"]}},
    },
}
