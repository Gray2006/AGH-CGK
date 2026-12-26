"""Explicit reasoning programs: symbolic + neural primitives, step checkpoints,
deferral for high-risk/high-uncertainty steps.

Free-text chain of thought is never recorded or audited as evidence; only
primitive names, structured inputs/outputs and hashes are recorded.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import canonical_bytes, sha256_hex


class ReasoningDeferred(Exception):
    """Raised when a step must go to T1/T2 review instead of continuing."""

    def __init__(self, run_id: str, step_index: int, reason: str, target_tier: str) -> None:
        super().__init__(f"reasoning deferred at step {step_index}: {reason} -> {target_tier}")
        self.run_id = run_id
        self.step_index = step_index
        self.reason = reason
        self.target_tier = target_tier


@dataclass(frozen=True)
class Primitive:
    name: str
    handler: Callable[[dict[str, Any]], dict[str, Any]]
    risky: bool = False


@dataclass
class StepRecord:
    step_index: int
    primitive: str
    inputs: dict[str, Any]
    output: dict[str, Any]
    inputs_hash: str
    output_hash: str
    checkpoint_hash: str
    key: str
    meta: dict[str, Any] = field(default_factory=dict)

    def to_event_payload(self) -> dict[str, Any]:
        payload = {
            "step_index": self.step_index,
            "primitive": self.primitive,
            "inputs": self.inputs,
            "output": self.output,
            "inputs_hash": self.inputs_hash,
            "output_hash": self.output_hash,
            "checkpoint_hash": self.checkpoint_hash,
        }
        if self.meta:
            payload["meta"] = dict(self.meta)
        return payload


@dataclass
class Hypothesis:
    hypothesis_id: str
    question_id: str
    statement: str
    evidence_refs: list[str]
    features: list[str] = field(default_factory=list)
    claim: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.0

    def to_event_payload(self) -> dict[str, Any]:
        return {
            "hypothesis_id": self.hypothesis_id,
            "question_id": self.question_id,
            "statement": self.statement,
            "evidence_refs": list(self.evidence_refs),
            "features": list(self.features),
        }


@dataclass
class ReasoningRun:
    run_id: str
    hypothesis_id: str
    steps: list[StepRecord] = field(default_factory=list)
    deferred: bool = False
    defer_reason: str | None = None
    target_tier: str | None = None

    def last_checkpoint(self) -> str:
        return self.steps[-1].checkpoint_hash if self.steps else ""

    def state_digest(self) -> str:
        return sha256_hex(
            {
                "run_id": self.run_id,
                "hypothesis_id": self.hypothesis_id,
                "steps": [
                    {
                        "i": s.step_index,
                        "p": s.primitive,
                        "in": s.inputs_hash,
                        "out": s.output_hash,
                        "cp": s.checkpoint_hash,
                    }
                    for s in self.steps
                ],
                "deferred": self.deferred,
                "defer_reason": self.defer_reason,
            }
        )


@dataclass
class ReasoningProgram:
    """Runs primitives in order; every step has a checkpoint hash and optional deferral."""

    primitives: dict[str, Primitive] = field(default_factory=dict)
    defer_on_risk: bool = True

    def register(self, primitive: Primitive) -> None:
        self.primitives[primitive.name] = primitive

    def step(
        self,
        run: ReasoningRun,
        primitive_name: str,
        payload: dict[str, Any],
        *,
        high_risk: bool = False,
        high_uncertainty: bool = False,
        step_index: int | None = None,
        meta: dict[str, Any] | None = None,
    ) -> StepRecord:
        primitive = self.primitives.get(primitive_name)
        if primitive is None:
            raise KeyError(f"unknown primitive: {primitive_name}")
        index = len(run.steps) if step_index is None else step_index
        if high_risk or (self.defer_on_risk and primitive.risky):
            run.deferred = True
            run.defer_reason = "high_risk"
            run.target_tier = "T1"
            raise ReasoningDeferred(run.run_id, index, "high_risk", "T1")
        if high_uncertainty:
            run.deferred = True
            run.defer_reason = "high_uncertainty"
            run.target_tier = "T2"
            raise ReasoningDeferred(run.run_id, index, "high_uncertainty", "T2")
        output = primitive.handler(payload)
        if not isinstance(output, dict):
            raise TypeError(f"primitive {primitive_name} must return a dict")
        inputs_hash = sha256_hex(payload)
        output_hash = sha256_hex(output)
        previous = run.last_checkpoint()
        checkpoint = sha256_hex(
            {
                "prev": previous,
                "index": index,
                "primitive": primitive_name,
                "inputs_hash": inputs_hash,
                "output_hash": output_hash,
            }
        )
        record = StepRecord(
            step_index=index,
            primitive=primitive_name,
            inputs=payload,
            output=output,
            inputs_hash=inputs_hash,
            output_hash=output_hash,
            checkpoint_hash=checkpoint,
            key=f"{run.run_id}:step:{index}",
            meta=dict(meta or {}),
        )
        run.steps.append(record)
        return record

    def verify_chain(self, run: ReasoningRun) -> bool:
        previous = ""
        for i, record in enumerate(run.steps):
            if record.step_index != i:
                return False
            if record.inputs_hash != sha256_hex(record.inputs):
                return False
            if record.output_hash != sha256_hex(record.output):
                return False
            if record.checkpoint_hash != sha256_hex(
                {
                    "prev": previous,
                    "index": i,
                    "primitive": record.primitive,
                    "inputs_hash": record.inputs_hash,
                    "output_hash": record.output_hash,
                }
            ):
                return False
            previous = record.checkpoint_hash
        return True


def builtin_primitives() -> dict[str, Primitive]:
    """Small, deterministic, offline primitives for tests and the mock loop."""

    def check_claim(payload: dict[str, Any]) -> dict[str, Any]:
        claim = str(payload.get("claim", ""))
        evidence = payload.get("evidence_claims", [])
        claim_hash = sha256_hex({"claim": claim})
        supported = bool(claim) and any(str(item) in (claim, claim_hash) for item in evidence)
        return {"supported": supported, "claim_hash": claim_hash}

    def count_support(payload: dict[str, Any]) -> dict[str, Any]:
        evidence_refs = list(payload.get("evidence_refs", []))
        return {"support": len(evidence_refs), "refs": evidence_refs}

    def risky_action(payload: dict[str, Any]) -> dict[str, Any]:
        return {"would_have_done": payload.get("action", "")}

    return {
        "check_claim": Primitive("check_claim", check_claim),
        "count_support": Primitive("count_support", count_support),
        "risky_action": Primitive("risky_action", risky_action, risky=True),
    }


def canonical_json(value: Any) -> str:
    return canonical_bytes(value).decode("utf-8")
