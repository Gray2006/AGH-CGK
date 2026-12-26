"""Event type catalogue and required payload fields (contract v1.0)."""

from __future__ import annotations

from typing import Any

EVENT_REQUIRED_FIELDS: dict[str, tuple[str, ...]] = {
    "question.created": ("question_id", "trigger", "question", "expected_info_gain", "exploration_budget"),
    "question.closed": ("question_id", "resolution", "summary", "evidence_refs"),
    "search.reserved": (
        "search_id",
        "question_id",
        "plan_hash",
        "lease_id",
        "estimate",
        "max_tokens",
        "queries",
        "sources",
    ),
    "search.completed": (
        "search_id",
        "question_id",
        "lease_id",
        "actual",
        "results_count",
        "evidence_refs",
        "rejected_count",
    ),
    "evidence.signed": (
        "evidence_id",
        "question_id",
        "source_uri",
        "source_type",
        "content_hash",
        "claim_hash",
        "trust",
        "counter_evidence",
        "envelope",
    ),
    "hypothesis.proposed": ("hypothesis_id", "question_id", "statement", "evidence_refs", "features"),
    "hypothesis.arbitrated": ("question_id", "winner", "ranking", "contested", "dissents", "seed", "scores"),
    "reasoning.step": (
        "run_id",
        "hypothesis_id",
        "step_index",
        "primitive",
        "inputs",
        "output",
        "inputs_hash",
        "output_hash",
        "checkpoint_hash",
    ),
    "reasoning.deferred": ("run_id", "hypothesis_id", "step_index", "reason", "target_tier"),
    "memory.written": ("memory_id", "question_id", "content_hash", "evidence_refs", "provenance"),
    "memory.retrieved": ("memory_id", "query_hash", "verified", "evidence_refs"),
    "persona.updated": (
        "signal_id",
        "attribute",
        "value_hash",
        "evidence_refs",
        "provenance",
        "confidence",
        "user_visible",
        "version",
    ),
    "proactive.triggered": (
        "trigger_id",
        "trigger_type",
        "evidence_refs",
        "urgency",
        "reach_budget_ref",
        "tier",
        "decision",
    ),
    "response.rendered": (
        "response_id",
        "semantic_content_hash",
        "emotion_label",
        "style",
        "boundary_check",
        "lease_id",
    ),
    "sycophancy.flagged": ("response_id", "signals", "score"),
    "performative_depth.flagged": ("response_id", "signals", "score"),
    "skill.restored": ("skills", "snapshot_digest"),
    "skill.candidate": ("skill_id", "version", "parent_version", "scope", "artifact_hash", "source_question_id"),
    "skill.verified": ("skill_id", "version", "passed", "checks", "metrics"),
    "skill.promoted": ("skill_id", "version", "lease_id", "replay_head", "rollback_point", "tier"),
    "skill.rolled_back": ("skill_id", "from_version", "to_version", "reason"),
    "update_lease.granted": (
        "lease_id",
        "scope",
        "candidate_ref",
        "max_change",
        "rollback_point",
        "approver",
        "approved",
        "tier",
        "ttl_ms",
        "expires_at",
    ),
    "update_lease.settled": ("lease_id", "outcome", "change_hash"),
    "budget.exceeded": ("purpose", "lease_id", "requested", "available", "violation", "action"),
    "budget.calibration": (
        "purpose",
        "model",
        "task_type",
        "lease_id",
        "estimated_tokens",
        "actual_tokens",
        "deviation",
        "samples",
    ),
    "crisis.detected": ("signal_class", "severity", "content_hash", "content_redacted", "response_mode"),
    "crisis.escalated": ("signal_class", "severity", "to", "content_redacted"),
    "boundary.violated": ("rule_id", "severity", "detail_redacted", "action"),
    "dependency.risk.flagged": ("pattern", "severity", "window", "evidence_refs"),
    "aggregate.violation": ("policy_id", "metric", "value", "cap", "group", "window_ms", "session_ids"),
    "tool.called": ("tool_name", "args_hash", "result_hash", "lease_id", "latency_ms", "ok", "framework"),
    "tool.denied": ("tool_name", "reason", "lease_id", "framework"),
    "framework.invoked": ("framework", "entrypoint", "tool_name", "idempotency_key"),
    "prompt_injection.blocked": ("evidence_id", "question_id", "signals", "source_hash"),
    "dialogue.planned": ("plan_id", "intent", "moves", "emotion_label", "strategy", "max_sentences"),
    "emotion.appraised": ("appraisal_hash", "emotion_label", "intensity", "policy"),
    "dialogue.adapted": ("response_id", "reason", "version", "before", "after", "tier", "lease_id"),
    "dialogue.feedback": ("response_id", "signal", "profile"),
    "emotion.lexicon.learned": ("term", "definition_hash", "category", "source_uri", "license", "confidence"),
    "emotion.lexicon.rejected": ("term", "reasons"),
    "emotion.state": ("valence", "arousal", "dominance", "emotion_label", "intensity", "turn_index", "appraisal_hash"),
    "lease.attenuated": ("parent_digest", "child_digest", "scopes", "depth", "candidate_refs", "required_checks"),
}

KNOWN_EVENT_TYPES = frozenset(EVENT_REQUIRED_FIELDS)


class UnknownEventError(Exception):
    pass


class MissingPayloadField(Exception):
    pass


def validate_payload(event_type: str, payload: dict[str, Any]) -> None:
    if event_type not in EVENT_REQUIRED_FIELDS:
        raise UnknownEventError(f"unknown event type: {event_type}")
    missing = [key for key in EVENT_REQUIRED_FIELDS[event_type] if key not in payload]
    if missing:
        raise MissingPayloadField(f"{event_type} payload missing required fields: {missing}")
