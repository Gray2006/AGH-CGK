"""Reasoning program tests: steps, checkpoints, deferral, no CoT auditing."""

from __future__ import annotations

import pytest

from agh_cgk.reasoning import (
    Primitive,
    ReasoningDeferred,
    ReasoningProgram,
    ReasoningRun,
    builtin_primitives,
)


def test_builtin_steps_have_chained_checkpoints():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="run-1", hypothesis_id="h-1")
    r1 = program.step(run, "check_claim", {"claim": "x", "evidence_claims": ["x"]})
    r2 = program.step(run, "count_support", {"evidence_refs": ["e-1", "e-2"]})
    assert r1.output["supported"] is True
    assert r2.output["support"] == 2
    assert r1.checkpoint_hash != r2.checkpoint_hash
    assert program.verify_chain(run) is True


def test_chain_detects_output_tamper():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="run-1", hypothesis_id="h-1")
    record = program.step(run, "check_claim", {"claim": "x", "evidence_claims": ["x"]})
    record.output["supported"] = False
    assert program.verify_chain(run) is False


def test_risky_primitive_defers_to_t1():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="run-1", hypothesis_id="h-1")
    with pytest.raises(ReasoningDeferred) as exc:
        program.step(run, "risky_action", {"action": "rm -rf"})
    assert exc.value.target_tier == "T1"
    assert run.deferred is True
    assert run.steps == []


def test_high_uncertainty_defers_to_t2():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="run-1", hypothesis_id="h-1")
    with pytest.raises(ReasoningDeferred) as exc:
        program.step(run, "check_claim", {"claim": "x", "evidence_claims": []}, high_uncertainty=True)
    assert exc.value.target_tier == "T2"
    assert run.defer_reason == "high_uncertainty"


def test_unknown_primitive_is_rejected():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="run-1", hypothesis_id="h-1")
    with pytest.raises(KeyError):
        program.step(run, "nope", {})


def test_step_records_do_not_contain_free_text_cot():
    program = ReasoningProgram(builtin_primitives())
    run = ReasoningRun(run_id="run-1", hypothesis_id="h-1")
    rec = program.step(run, "check_claim", {"claim": "x", "evidence_claims": ["x"]})
    payload = rec.to_event_payload()
    assert "cot" not in payload and "thoughts" not in payload
    assert set(payload) == {
        "step_index",
        "primitive",
        "inputs",
        "output",
        "inputs_hash",
        "output_hash",
        "checkpoint_hash",
    }


def test_custom_primitive_must_return_dict():
    program = ReasoningProgram({"bad": Primitive("bad", lambda p: "not a dict")})
    run = ReasoningRun(run_id="r", hypothesis_id="h")
    with pytest.raises(TypeError):
        program.step(run, "bad", {})
