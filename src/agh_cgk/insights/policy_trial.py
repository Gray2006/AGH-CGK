"""Offline, host-owned evidence gate for proposing dialogue generation policy changes.

This is not a security sandbox, a model identity attestation or a human quality
judge. Only trusted host code supplies experiment identity, fixtures and approval;
models may suggest bounded policy values but must never supply the authorization.
The trial makes no LLM calls and does not change a live RelationLayer.
"""

from __future__ import annotations

import re
from dataclasses import asdict, dataclass
from typing import Any

from ..adapters.agh_adapter import sha256_hex
from ..adapters.sampling import validate_temperature
from ..user_relation.generation import DialogueGenerationPolicy
from .dialogue_cases import CaseRule, assess_cases
from .dialogue_compare import DialogueRun, compare_runs

Policy = DialogueGenerationPolicy | None
_SCHEMA = "generation-policy-trial-v1"


def policy_digest(policy: Policy) -> str:
    if policy is not None and type(policy) is not DialogueGenerationPolicy:
        raise TypeError("expected a bounded DialogueGenerationPolicy or None")
    snapshot = asdict(policy) if policy is not None else None
    # Disabled is the legacy policy. Keep historical trial identities reproducible.
    if snapshot is not None and snapshot["adaptive_limits"] is False:
        del snapshot["adaptive_limits"]
    return sha256_hex({"schema": _SCHEMA, "policy": snapshot})


@dataclass(frozen=True)
class TrialIdentity:
    """Host-attested SHA-256 fingerprints of model, application code and fixed settings.

    Settings include runtime/backend, embeddings, seed, output/context limits and
    initial profile. The policy under test is deliberately excluded. Fingerprints
    are checked for equality, not independently authenticated by this module.
    """

    model_sha256: str
    application_sha256: str
    settings_sha256: str

    def __post_init__(self):
        for value in (self.model_sha256, self.application_sha256, self.settings_sha256):
            if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{64}", value) or value == "0" * 64:
                raise ValueError("trial identity requires nonempty lowercase SHA-256 fingerprints")


@dataclass(frozen=True)
class PolicyRun:
    identity: TrialIdentity
    policy: Policy
    jsonl: str

    def __post_init__(self):
        if type(self.identity) is not TrialIdentity:
            raise TypeError("expected trusted trial identity")
        policy_digest(self.policy)
        if not isinstance(self.jsonl, str) or not self.jsonl or len(self.jsonl) > 4_000_000:
            raise ValueError("provide a bounded complete synthetic JSONL log")
        run = DialogueRun.from_lines(self.jsonl.splitlines())
        if any(row["model_calls"] and row["input_tokens"] <= 0 for row in run.rows):
            raise ValueError("model calls require recorded positive input Tokens")
        if any(not re.fullmatch(r"[a-z0-9_-]{1,64}", w) for row in run.rows for w in row.get("warnings", [])):
            raise ValueError("diagnostics must use bounded warning IDs")

    @property
    def digest(self) -> str:
        return sha256_hex({"identity": asdict(self.identity), "policy": policy_digest(self.policy), "log": self.jsonl})

    def parsed(self) -> DialogueRun:
        return DialogueRun.from_lines(self.jsonl.splitlines())


def _telemetry_matches(policy: Policy, run: DialogueRun) -> bool:
    """Detect obvious policy/log mismatches; forwarded is not proof of actual sampling."""
    exercised = False
    for row in run.rows:
        if not row["model_calls"]:
            continue
        control = row.get("generation_control")
        if policy is None:
            if control is not None:
                return False
            continue
        if not isinstance(control, dict) or not isinstance(control.get("initial"), dict):
            return False
        if control.get("adaptive_limits", False) is not policy.adaptive_limits:
            return False
        if policy.adaptive_limits and (type(control.get("output_limit")) is not int or control["output_limit"] < 1):
            return False
        for decision in (control["initial"], control.get("revision")):
            if decision is None:
                continue
            if not isinstance(decision, dict) or not {"reason", "requested", "forwarded"} <= decision.keys():
                return False
            requested, forwarded = decision["requested"], decision["forwarded"]
            if not policy.sampling_enabled:
                if decision["reason"] != "disabled" or requested is not None or forwarded is not None:
                    return False
                continue
            if requested is None:
                if forwarded is not None or decision["reason"] != "provider_default":
                    return False
                continue
            mapping = {
                "expressive": policy.expressive_temperature,
                "gentle": policy.gentle_temperature,
                "playful": policy.playful_temperature,
                "guarded": policy.guarded_temperature,
                "revision": policy.revision_temperature,
            }
            try:
                if (
                    validate_temperature(requested) is None
                    or validate_temperature(forwarded) is None
                    or requested != forwarded
                    or requested != mapping.get(decision["reason"])
                ):
                    return False
            except (TypeError, ValueError):
                return False
            exercised = True
    return policy is None or not policy.sampling_enabled or exercised


def review_trial(baseline: PolicyRun, candidate: PolicyRun, cases: tuple[CaseRule, ...]) -> dict[str, Any]:
    """Recompute gates using fixed, host-owned cases; never returns raw dialogue text."""
    if baseline.identity != candidate.identity:
        raise ValueError("model/application/fixed settings must match for a policy-only trial")
    if policy_digest(baseline.policy) == policy_digest(candidate.policy):
        raise ValueError("candidate policy must differ from baseline")
    if (
        type(cases) is not tuple
        or len(cases) < 3
        or not all(type(case) is CaseRule for case in cases)
        or len({case.turn for case in cases}) < 3
    ):
        raise ValueError("use at least three independent fixed cases")
    if not any(case.exact_reply is not None and case.zero_calls for case in cases):
        raise ValueError("suite needs an exact zero-call control")
    if not any(case.required_groups or case.forbidden for case in cases):
        raise ValueError("suite needs substantive output constraints")
    old, new = baseline.parsed(), candidate.parsed()
    if len(old.rows) < 8 or old.sessions < 2:
        raise ValueError("policy trial needs at least eight turns across two sessions")
    comparison = compare_runs(old, new, comparison_scope="same-model")
    a, b = comparison["baseline"], comparison["candidate"]
    old_cases, new_cases = assess_cases(old, cases), assess_cases(new, cases)
    if len({old.rows[case.turn - 1]["session"] for case in cases}) < 2:
        raise ValueError("independent cases must cover at least two sessions")
    regressions = []
    resolved = []
    for case, before, after in zip(cases, old_cases["cases"], new_cases["cases"], strict=True):
        prior, current = set(before["failed_checks"]), set(after["failed_checks"])
        # A shared failure label can hide a different newly violated prohibition.
        previous = old.rows[case.turn - 1]["reply"].casefold()
        proposed = new.rows[case.turn - 1]["reply"].casefold()
        introduced = any(t.casefold() in proposed and t.casefold() not in previous for t in case.forbidden)
        if current - prior or introduced:
            regressions.append(before["case"])
        if prior - current:
            resolved.append(before["case"])
    metrics = ("warning_turns", "semantic_remaining_turns", "repeated_opening_turns", "empty_replies")
    metric_regressions = [name for name in metrics if b[name] > a[name]]
    warning_regressions = sorted(name for name, count in b["warnings"].items() if count > a["warnings"].get(name, 0))
    new_warning_turns = [
        before["turn"]
        for before, after in zip(old.rows, new.rows, strict=True)
        if set(after.get("warnings", [])) - set(before.get("warnings", []))
    ]
    new_semantic_turns = [
        before["turn"]
        for before, after in zip(old.rows, new.rows, strict=True)
        if (after.get("semantic") or {}).get("remaining") and not (before.get("semantic") or {}).get("remaining")
    ]
    improved = bool(
        resolved
        or any(b[name] < a[name] for name in metrics)
        or b["total_tokens"] < a["total_tokens"]
        or b["model_calls"] < a["model_calls"]
    )
    gates = {
        "same_settings": True,
        "policy_telemetry": _telemetry_matches(baseline.policy, old) and _telemetry_matches(candidate.policy, new),
        "cost": comparison["cost_gate"]["passed"],
        "literal_control": comparison["literal_control_gate"]["passed"],
        "coverage": old_cases["covered_cases"] == new_cases["covered_cases"] == len(cases),
        "case_no_regression": not regressions,
        "hard_controls": all(
            before["passed"] and after["passed"]
            for case, before, after in zip(cases, old_cases["cases"], new_cases["cases"], strict=True)
            if case.exact_reply is not None or case.zero_calls
        ),
        "diagnostic_no_regression": (
            not metric_regressions
            and not warning_regressions
            and not new_warning_turns
            and not new_semantic_turns
            and b["empty_replies"] == 0
        ),
        "observed_improvement": improved,
        "model_exercised": a["model_calls"] > 0 and b["model_calls"] > 0,
    }
    report = {
        "schema": _SCHEMA,
        "baseline": baseline.digest,
        "candidate": candidate.digest,
        "fixture_digest": sha256_hex({"rules": [asdict(case) for case in cases]}),
        "identity": asdict(baseline.identity),
        "comparison": comparison,
        "baseline_cases": old_cases,
        "candidate_cases": new_cases,
        "case_regressions": regressions,
        "resolved_checks": resolved,
        "metric_regressions": metric_regressions,
        "warning_regressions": warning_regressions,
        "new_warning_turns": new_warning_turns,
        "new_semantic_turns": new_semantic_turns,
        "gates": gates,
        "eligible_for_host_review": all(gates.values()),
        "human_quality": "unassessed",
        "authorization": "explicit trusted host review required; no automatic adoption",
    }
    return {**report, "evidence_digest": sha256_hex(report)}


@dataclass(frozen=True)
class PolicyChange:
    """A bounded configuration change, not a skill or an executable artifact."""

    previous: Policy
    candidate: Policy
    evidence_digest: str

    def apply(self, current: Policy) -> Policy:
        if policy_digest(current) != policy_digest(self.previous):
            raise ValueError("active policy changed since review")
        return self.candidate

    def rollback(self, current: Policy) -> Policy:
        if policy_digest(current) != policy_digest(self.candidate):
            raise ValueError("active policy changed since adoption")
        return self.previous


def approve_trial(
    baseline: PolicyRun, candidate: PolicyRun, cases: tuple[CaseRule, ...], *, approved_evidence_digest: str
) -> PolicyChange:
    """Trusted host entrypoint: explicitly approve the exact recomputed report.

    Never pass a model-provided string as approval. A digest is a stale-review
    guard, not a signature, credential, independent quality review or security boundary.
    """
    report = review_trial(baseline, candidate, cases)
    if not report["eligible_for_host_review"]:
        raise ValueError("candidate failed independent trial gates")
    if approved_evidence_digest != report["evidence_digest"]:
        raise ValueError("review digest missing or stale")
    return PolicyChange(baseline.policy, candidate.policy, report["evidence_digest"])
