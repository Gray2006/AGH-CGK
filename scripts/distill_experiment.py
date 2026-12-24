"""P1 distillation experiment: teacher pool -> student adapter; report tokens/quality/diversity."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))


from agh_cgk.distill import TeacherPoolCompiler  # noqa: E402
from agh_cgk.events.clock import FakeClock  # noqa: E402
from agh_cgk.loop import CGKContext, LearningLoop  # noqa: E402
from agh_cgk.skills import DiversityGate  # noqa: E402

TEACHER_TEXTS = [
    (
        "Rayleigh scattering explains the blue sky: air molecules scatter shorter wavelengths far more strongly; "
        "although violet scatters too, our eyes are less sensitive to it. Does that make sense?"
    ),
    (
        "When sunlight enters the atmosphere, blue light is scattered in all directions by tiny air molecules. "
        "However, the effect is strongest at short wavelengths; therefore the clear sky appears blue."
    ),
]

STUDENT_TEXT = (
    "Air scatters blue light more than red because of Rayleigh scattering. "
    "But why is the sky not violet? Our eyes are less sensitive to violet, and sunlight has less violet energy. "
    "Does that answer your question?"
)


def _teacher_artifact_nodes() -> list[str]:
    return list(TEACHER_TEXTS)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "docs" / "reports" / "distill_report.json"))
    args = parser.parse_args()
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    gate = DiversityGate()
    # Baseline: teacher text itself is the output (no distillation).
    baseline = [gate.check(t) for t in TEACHER_TEXTS]
    baseline_diverse = sum(1 for r in baseline if r.passed) / len(baseline)
    baseline_tokens = sum(len(t.split()) for t in TEACHER_TEXTS)
    # Register a teacher skill candidate and verify it (verified teacher pool).
    skill = loop.learn_skill(
        question_id="q-teacher",
        skill_id="skill:sky-teacher",
        version="1.0.0",
        artifact=TEACHER_TEXTS[0],
        tier="T1",
        approver="system:cgk-verifier",
    )
    assert skill["promoted"] is True
    verified_teacher = {
        "skill_id": "skill:sky-teacher",
        "version": "1.0.0",
        "artifact_hash": "teacher-artifact-hash",
        "provenance": {"signer": "hmac-sha256:cgk", "signature": "teacher-sig"},
        "verified": True,
    }
    lease = ctx.leases.request(
        lease_id="ul-distill-1",
        agent_id=ctx.agent_id,
        scope="adapter",
        candidate_ref="distill:distill-1@2.0",
        max_change={"max_artifacts": 1, "max_diff_lines": 50},
        rollback_point="student:1.0",
        approver="human:operator",
        tier="T1",
        ttl_ms=60_000,
    )
    compiler = TeacherPoolCompiler(ctx.leases, ctx.skills)
    plan = compiler.compile_teacher_pool(
        plan_id="distill-1",
        teachers=[verified_teacher],
        dataset=TEACHER_TEXTS,
        student_version="2.0",
        lease_id=lease.lease_id,
        applicant=ctx.agent_id,
    )
    promoted = compiler.promote_student(
        plan,
        skill_graph=ctx.skills,
        applicant=ctx.agent_id,
        tier="T1",
        approver="human:operator",
        human_approved=True,
        user_facing=True,
        candidate_text=STUDENT_TEXT,
    )
    student_report = gate.check(STUDENT_TEXT)
    report = {
        "mode": "mock",
        "baseline": {
            "teacher_samples": len(TEACHER_TEXTS),
            "tokens_estimated": baseline_tokens,
            "diversity_pass_rate": round(baseline_diverse, 4),
        },
        "distilled": {
            "student_tokens_estimated": len(STUDENT_TEXT.split()),
            "diversity": student_report.to_dict(),
            "diversity_passed": student_report.passed,
            "promoted": bool(promoted.get("promoted", True)),
            "lease_id": plan.lease_id,
            "dataset_hash": plan.dataset_hash,
            "teacher_count": len(plan.teachers),
        },
        "token_reduction_ratio": round(1 - len(STUDENT_TEXT.split()) / max(baseline_tokens, 1), 4),
        "governance_tax": {
            "update_events": len([e for e in ctx.store.events if e.purpose == "update"]),
            "governed": True,
        },
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["distilled"]["promoted"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
