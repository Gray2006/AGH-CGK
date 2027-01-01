"""Local non-approval restart fence for an explicitly opted-in discovered trial.

Digest identifiers are not anonymity or signatures. Untrusted JSON never restores
a verified policy; two new independent host rounds are required after restart.
"""
from __future__ import annotations

import hashlib
import json
import re
from copy import deepcopy

from .expression import EXPRESSION_KEYS

SCHEMA = "cgk.paired-trial-restart/1"
MAX_USED = 64
SCENES = frozenset(key.partition(".")[0] for key in EXPRESSION_KEYS)
RATINGS = frozenset(("liked", "accepted", "disliked", "corrected"))
PAUSE_REASONS = frozenset(
    (
        "source_withdrawn",
        "recycled_answer",
        "unsupported_or_unwanted",
        "invalid_delivery",
        "dimension_regression",
        "target_missed",
        "insufficient_wins",
        "delivery_violation",
        "review_due",
        "fact_correction",
        "negative_streak",
        "review_history_full",
    )
)
FIELDS = frozenset(
    (
        "schema", "scene", "source", "source_identity", "previous_status",
        "pause_reason", "used_prompts", "used_answers", "checksum",
    )
)


def _digest(value) -> str:
    payload = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _hex(value) -> bool:
    return type(value) is str and bool(re.fullmatch(r"[0-9a-f]{64}", value))


def source_identity(memory, source) -> str | None:
    """Bind selection to existing finite traces/outcomes and rated response IDs."""
    records = []
    for rid, signal in sorted(source.items()):
        if (
            memory.rated.get(rid) != signal
            or rid not in memory.review_traces
            or rid not in memory.outcomes.rows
            or rid not in memory.expression_moves
            or rid not in memory.moves
        ):
            return None
        records.append(
            (
                rid, signal, memory.moves[rid], memory.expression_moves[rid],
                memory.review_traces[rid], memory.outcomes.rows[rid],
            )
        )
    return _digest(records)


def _valid_ids(values) -> bool:
    return (
        type(values) is list
        and len(values) <= MAX_USED
        and all(_hex(value) for value in values)
        and values == sorted(set(values))
    )


def validate_fence(raw):
    """Validate bounded local metadata and checksum; not an authentication proof."""
    if type(raw) is not dict or set(raw) != FIELDS or raw["schema"] != SCHEMA:
        raise ValueError("invalid paired trial restart checkpoint schema")
    source = raw["source"]
    status = raw["previous_status"]
    reason = raw["pause_reason"]
    prompts, answers = raw["used_prompts"], raw["used_answers"]
    if (
        type(raw["scene"]) is not str
        or raw["scene"] not in SCENES
        or type(source) is not dict
        or not 8 <= len(source) <= 64
        or any(type(rid) is not str or not 1 <= len(rid) <= 200 for rid in source)
        or any(type(signal) is not str or signal not in RATINGS for signal in source.values())
        or not _hex(raw["source_identity"])
        or type(status) is not str
        or status not in ("pending", "verified", "paused")
        or type(reason) is not str
        or (reason not in PAUSE_REASONS if status == "paused" else bool(reason))
        or not _valid_ids(prompts)
        or not _valid_ids(answers)
        or len(prompts) % 4
        or len(answers) > len(prompts)
        or (status == "verified" and len(prompts) < 8)
        or not _hex(raw["checksum"])
    ):
        raise ValueError("invalid paired trial restart checkpoint bounds")
    body = {k: raw[k] for k in FIELDS if k != "checksum"}
    if _digest(body) != raw["checksum"]:
        raise ValueError("paired trial restart checkpoint checksum mismatch")
    return deepcopy(raw)


def make_fence(trial):
    """Only a discovered, explicitly durable trial has a source identity."""
    if not getattr(trial, "_restart_bounded", False) or not trial._source_identity:
        return None
    body = {
        "schema": SCHEMA,
        "scene": trial.scene,
        "source": dict(trial._source),
        "source_identity": trial._source_identity,
        "previous_status": trial.status,
        "pause_reason": trial._reason,
        "used_prompts": sorted(trial.seen - trial._source_queries),
        "used_answers": sorted(trial._answers),
    }
    return validate_fence({**body, "checksum": _digest(body)})


def restore_fence(memory, raw):
    """Recompute original nomination; restore refusal/history, never approval."""
    from .paired import PairedTrial

    fence = validate_fence(raw)
    source = fence["source"]
    trial = PairedTrial.discover(memory, fence["scene"], source_ids=set(source), durable=True)
    if trial is None or trial._source != source or trial._source_identity != fence["source_identity"]:
        return None, "source_changed"
    used = set(fence["used_prompts"])
    if used & trial._source_queries:
        raise ValueError("paired trial restart overlaps source and holdout")
    trial.seen.update(used)
    trial._answers.update(fence["used_answers"])
    if fence["previous_status"] == "paused":
        trial._reason = fence["pause_reason"]
    elif len(used) >= MAX_USED:
        trial._reason = "review_history_full"
    # _rounds, _parts, _delivered and current streak are fresh by construction.
    # Prior rounds never count toward the new approval threshold.
    return trial, ""
