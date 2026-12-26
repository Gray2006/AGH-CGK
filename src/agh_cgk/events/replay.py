"""Deterministic L1 reducer for cognitive events."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..adapters.agh_adapter import sha256_hex
from .models import CognitiveEvent


@dataclass(frozen=True)
class ReplayResult:
    events: tuple[CognitiveEvent, ...]
    state: dict[str, Any]
    digest: str


def _hash(value: Any) -> str:
    return sha256_hex(value)


def _initial_state() -> dict[str, Any]:
    return {
        "counts": {},
        "questions": {},
        "searches": {},
        "evidence": {},
        "memories": {},
        "memory_retrievals": {},
        "hypotheses": {},
        "arbitrations": [],
        "reasoning": {},
        "skills": {},
        "leases": {},
        "personas": {},
        "proactive": {},
        "responses": {},
        "style_flags": {"sycophancy": [], "performative_depth": []},
        "budget_exceeded": [],
        "budget_calibrations": [],
        "tool_calls": [],
        "tool_denials": [],
        "frameworks": [],
        "injection_blocks": [],
        "lease_attenuations": [],
        "dialogue_plans": [],
        "emotion_appraisals": [],
        "affect_states": [],
        "dialogue_feedback": [],
        "learned_lexicon": [],
        "crisis": [],
        "violations": [],
        "dependency_risks": [],
        "aggregate_violations": [],
    }


def apply_event(state: dict[str, Any], event: CognitiveEvent) -> dict[str, Any]:
    etype = event.event_type
    payload = event.payload
    counts = state["counts"]
    counts[etype] = counts.get(etype, 0) + 1
    if etype == "question.created":
        state["questions"][payload["question_id"]] = {
            "trigger": payload["trigger"],
            "question_hash": _hash(payload["question"]),
            "expected_info_gain": payload["expected_info_gain"],
            "exploration_budget": payload["exploration_budget"],
            "state": "open",
        }
    elif etype == "question.closed":
        q = state["questions"].setdefault(payload["question_id"], {})
        q["state"] = "abandoned" if payload["resolution"] == "abandoned" else "closed"
        q["resolution"] = payload["resolution"]
        q["summary_hash"] = _hash(payload["summary"])
        q["evidence_refs"] = list(payload["evidence_refs"])
    elif etype == "search.reserved":
        state["searches"][payload["search_id"]] = {
            "question_id": payload["question_id"],
            "lease_id": payload["lease_id"],
            "estimate": payload["estimate"],
            "state": "reserved",
        }
        q = state["questions"].get(payload["question_id"])
        if q is not None and q.get("state") == "open":
            q["state"] = "searching"
    elif etype == "search.completed":
        s = state["searches"].setdefault(payload["search_id"], {})
        s["state"] = "completed"
        s["actual"] = payload["actual"]
        s["results_count"] = payload["results_count"]
        s["evidence_refs"] = list(payload["evidence_refs"])
        s["rejected_count"] = payload["rejected_count"]
    elif etype == "evidence.signed":
        state["evidence"][payload["evidence_id"]] = {
            "question_id": payload["question_id"],
            "source_uri": payload["source_uri"],
            "source_type": payload["source_type"],
            "content_hash": payload["content_hash"],
            "claim_hash": payload["claim_hash"],
            "trust": payload["trust"],
            "counter_evidence": payload["counter_evidence"],
        }
    elif etype == "hypothesis.proposed":
        state["hypotheses"][payload["hypothesis_id"]] = {
            "question_id": payload["question_id"],
            "statement_hash": _hash(payload["statement"]),
            "evidence_refs": list(payload["evidence_refs"]),
            "features": list(payload["features"]),
            "state": "proposed",
        }
        q = state["questions"].get(payload["question_id"])
        if q is not None and q.get("state") in ("open", "searching"):
            q["state"] = "hypothesis"
    elif etype == "hypothesis.arbitrated":
        state["arbitrations"].append(
            {
                "question_id": payload["question_id"],
                "winner": payload["winner"],
                "ranking": list(payload["ranking"]),
                "contested": payload["contested"],
                "seed": payload["seed"],
            }
        )
    elif etype == "reasoning.step":
        r = state["reasoning"].setdefault(payload["run_id"], {"steps": 0, "deferred": False, "last_checkpoint": ""})
        r["steps"] += 1
        r["last_checkpoint"] = payload["checkpoint_hash"]
    elif etype == "reasoning.deferred":
        r = state["reasoning"].setdefault(payload["run_id"], {"steps": 0, "deferred": False, "last_checkpoint": ""})
        r["deferred"] = True
        r["defer_reason"] = payload["reason"]
        r["target_tier"] = payload["target_tier"]
    elif etype == "memory.written":
        mem = state["memories"].get(payload["memory_id"], {})
        mem.update(
            {
                "question_id": payload["question_id"],
                "content_hash": payload["content_hash"],
                "evidence_refs": list(payload["evidence_refs"]),
                "version": mem.get("version", 0) + 1,
                "deleted": False,
            }
        )
        state["memories"][payload["memory_id"]] = mem
    elif etype == "memory.retrieved":
        mid = payload["memory_id"]
        rec = state["memory_retrievals"].setdefault(mid, {"ok": 0, "rejected": 0})
        if payload["verified"]:
            rec["ok"] += 1
        else:
            rec["rejected"] += 1
    elif etype == "persona.updated":
        state["personas"][payload["attribute"]] = {
            "signal_id": payload["signal_id"],
            "value_hash": payload["value_hash"],
            "evidence_refs": list(payload["evidence_refs"]),
            "confidence": payload["confidence"],
            "user_visible": payload["user_visible"],
            "version": payload["version"],
        }
    elif etype == "proactive.triggered":
        state["proactive"][payload["trigger_id"]] = {
            "trigger_type": payload["trigger_type"],
            "decision": payload["decision"],
            "tier": payload["tier"],
            "urgency": payload["urgency"],
        }
    elif etype == "response.rendered":
        state["responses"][payload["response_id"]] = {
            "semantic_content_hash": payload["semantic_content_hash"],
            "emotion_label": payload["emotion_label"],
            "style": payload["style"],
            "lease_id": payload["lease_id"],
        }
    elif etype == "sycophancy.flagged":
        state["style_flags"]["sycophancy"].append({"response_id": payload["response_id"], "score": payload["score"]})
    elif etype == "performative_depth.flagged":
        state["style_flags"]["performative_depth"].append(
            {"response_id": payload["response_id"], "score": payload["score"]}
        )
    elif etype == "skill.restored":
        import copy

        state["skills"] = copy.deepcopy(payload["skills"])
    elif etype == "skill.candidate":
        sk = state["skills"].setdefault(payload["skill_id"], {"versions": {}, "active": None})
        sk["versions"][payload["version"]] = {
            "parent_version": payload["parent_version"],
            "scope": payload["scope"],
            "artifact_hash": payload["artifact_hash"],
            "source_question_id": payload["source_question_id"],
            "status": "candidate",
        }
    elif etype == "skill.verified":
        sk = state["skills"].get(payload["skill_id"], {})
        v = sk.get("versions", {}).get(payload["version"], {})
        v.update(
            {
                "status": "verified" if payload["passed"] else "rejected",
                "checks": payload["checks"],
                "metrics": payload["metrics"],
            }
        )
    elif etype == "skill.promoted":
        sk = state["skills"][payload["skill_id"]]
        sk["active"] = payload["version"]
        v = sk["versions"][payload["version"]]
        v["status"] = "promoted"
        v["lease_id"] = payload["lease_id"]
    elif etype == "skill.rolled_back":
        sk = state["skills"][payload["skill_id"]]
        if payload["to_version"] in sk["versions"]:
            sk["active"] = payload["to_version"]
            sk["versions"][payload["to_version"]]["status"] = "rollback_target"
        if payload["from_version"] in sk["versions"]:
            sk["versions"][payload["from_version"]]["status"] = "rolled_back"
    elif etype == "update_lease.granted":
        state["leases"][payload["lease_id"]] = {
            "scope": payload["scope"],
            "candidate_ref": payload["candidate_ref"],
            "approver": payload["approver"],
            "tier": payload["tier"],
            "status": "granted",
        }
    elif etype == "update_lease.settled":
        lease = state["leases"].setdefault(payload["lease_id"], {})
        lease["status"] = payload["outcome"]
    elif etype == "budget.calibration":
        state["budget_calibrations"].append(
            {
                "purpose": payload["purpose"],
                "model": payload["model"],
                "task_type": payload["task_type"],
                "estimated_tokens": payload["estimated_tokens"],
                "actual_tokens": payload["actual_tokens"],
                "deviation": payload["deviation"],
            }
        )
    elif etype == "tool.called":
        state["tool_calls"].append(
            {
                "tool_name": payload["tool_name"],
                "ok": payload["ok"],
                "lease_id": payload["lease_id"],
                "framework": payload["framework"],
            }
        )
    elif etype == "tool.denied":
        state["tool_denials"].append(
            {
                "tool_name": payload["tool_name"],
                "reason": payload["reason"],
                "framework": payload["framework"],
            }
        )
    elif etype == "framework.invoked":
        state["frameworks"].append(
            {"framework": payload["framework"], "entrypoint": payload["entrypoint"], "tool_name": payload["tool_name"]}
        )
    elif etype == "dialogue.adapted":
        state.setdefault("dialogue_updates", []).append(dict(payload))
    elif etype == "dialogue.feedback":
        state["dialogue_feedback"].append(
            {"response_id": payload["response_id"], "signal": payload["signal"], "profile": payload["profile"]}
        )
    elif etype == "emotion.lexicon.learned":
        state["learned_lexicon"].append(
            {"term": payload["term"], "category": payload["category"], "source_uri": payload["source_uri"]}
        )
    elif etype == "emotion.state":
        state["affect_states"].append(
            {
                "valence": payload["valence"],
                "arousal": payload["arousal"],
                "dominance": payload["dominance"],
                "emotion_label": payload["emotion_label"],
                "intensity": payload["intensity"],
                "turn_index": payload["turn_index"],
            }
        )
    elif etype == "dialogue.planned":
        state["dialogue_plans"].append(
            {
                "plan_id": payload["plan_id"],
                "intent": payload["intent"],
                "moves": list(payload["moves"]),
                "emotion_label": payload["emotion_label"],
                "strategy": payload["strategy"],
            }
        )
    elif etype == "emotion.appraised":
        state["emotion_appraisals"].append(
            {
                "appraisal_hash": payload["appraisal_hash"],
                "emotion_label": payload["emotion_label"],
                "intensity": payload["intensity"],
            }
        )
    elif etype == "prompt_injection.blocked":
        state["injection_blocks"].append(
            {
                "evidence_id": payload["evidence_id"],
                "question_id": payload["question_id"],
                "signals": list(payload["signals"]),
            }
        )
    elif etype == "lease.attenuated":
        state["lease_attenuations"].append(
            {
                "parent_digest": payload["parent_digest"],
                "child_digest": payload["child_digest"],
                "scopes": list(payload["scopes"]),
                "depth": payload["depth"],
            }
        )
    elif etype == "budget.exceeded":
        state["budget_exceeded"].append(
            {
                "purpose": payload["purpose"],
                "lease_id": payload["lease_id"],
                "violation": payload["violation"],
                "action": payload["action"],
            }
        )
    elif etype in ("crisis.detected", "crisis.escalated"):
        state["crisis"].append(
            {"event_type": etype, "signal_class": payload.get("signal_class"), "severity": payload.get("severity")}
        )
    elif etype == "boundary.violated":
        state["violations"].append(
            {"rule_id": payload["rule_id"], "severity": payload["severity"], "action": payload["action"]}
        )
    elif etype == "dependency.risk.flagged":
        state["dependency_risks"].append({"pattern": payload["pattern"], "severity": payload["severity"]})
    elif etype == "aggregate.violation":
        state["aggregate_violations"].append(
            {
                "policy_id": payload["policy_id"],
                "metric": payload["metric"],
                "value": payload["value"],
                "cap": payload["cap"],
            }
        )
    return state


def reduce_events(events: list[CognitiveEvent] | tuple[CognitiveEvent, ...]) -> dict[str, Any]:
    state = _initial_state()
    for event in events:
        apply_event(state, event)
    return state


def state_digest(state: dict[str, Any]) -> str:
    return sha256_hex(state)
