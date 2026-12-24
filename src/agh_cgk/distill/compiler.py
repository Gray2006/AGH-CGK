"""Compile a teacher pool from verified skill candidates into a governed student adapter.

Students carry teacher provenance, a dataset hash, an adapter UpdateLease and must
pass replay + contract + diversity before promotion.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..adapters.agh_adapter import sha256_hex
from ..leases.lease import UpdateLeaseManager
from ..skills.graph import SkillGraph


@dataclass
class DistillationPlan:
    plan_id: str
    teachers: list[dict[str, Any]]
    dataset_hash: str
    student_version: str
    lease_id: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "plan_id": self.plan_id,
            "dataset_hash": self.dataset_hash,
            "student_version": self.student_version,
            "lease_id": self.lease_id,
            "teachers": list(self.teachers),
        }


@dataclass
class TeacherPoolCompiler:
    """Builds a distillation plan; refuses unverified teachers or a non-adapter lease."""

    leases: UpdateLeaseManager
    skills: SkillGraph | None = None

    @staticmethod
    def student_skill_id(plan_id: str) -> str:
        return f"distill:{plan_id}"

    @classmethod
    def student_candidate_ref(cls, plan_id: str, student_version: str) -> str:
        return f"{cls.student_skill_id(plan_id)}@{student_version}"

    def compile_teacher_pool(
        self,
        *,
        plan_id: str,
        teachers: list[dict[str, Any]],
        dataset: list[str],
        student_version: str,
        lease_id: str,
        applicant: str,
    ) -> DistillationPlan:
        if not teachers:
            raise ValueError("teacher pool must not be empty")
        if not dataset:
            raise ValueError("distillation dataset must not be empty")
        normalised: list[dict[str, Any]] = []
        for teacher in teachers:
            if not teacher.get("verified"):
                raise ValueError(f"teacher {teacher.get('skill_id')} is not verified")
            if not teacher.get("provenance"):
                raise ValueError(f"teacher {teacher.get('skill_id')} lacks provenance")
            normalised.append(
                {
                    "skill_id": teacher.get("skill_id"),
                    "version": teacher.get("version"),
                    "artifact_hash": teacher.get("artifact_hash"),
                    "provenance": teacher.get("provenance"),
                }
            )
        canonical_ref = self.student_candidate_ref(plan_id, student_version)
        try:
            lease = self.leases.validate_for_use(
                lease_id, agent_id=applicant, scope="adapter", candidate_ref=canonical_ref
            )
        except Exception as exc:
            if getattr(exc, "code", "") != "candidate_mismatch":
                raise
            # Backward compatible with the legacy student:<version> candidate ref.
            lease = self.leases.validate_for_use(
                lease_id, agent_id=applicant, scope="adapter", candidate_ref=f"student:{student_version}"
            )
        if lease.scope != "adapter":
            raise ValueError("distillation requires an adapter-scope lease")
        dataset_hash = sha256_hex({"dataset": dataset, "teachers": normalised})
        return DistillationPlan(
            plan_id=plan_id,
            teachers=normalised,
            dataset_hash=dataset_hash,
            student_version=student_version,
            lease_id=lease_id,
        )

    def promote_student(
        self,
        plan: DistillationPlan,
        *,
        skill_graph: SkillGraph,
        applicant: str,
        tier: str = "T1",
        approver: str = "system:cgk-verifier",
        human_approved: bool = False,
        formal_proof_hash: str | None = None,
        user_facing: bool = True,
        candidate_text: str | None = None,
    ) -> dict[str, Any]:
        artifact = candidate_text or (
            f"Distilled student adapter for version {plan.student_version}: "
            "it learns from verified teachers, keeps provenance chains, and must pass replay, "
            "contract checks and the diversity gate before any promotion."
        )
        cand = skill_graph.candidate(
            skill_id=self.student_skill_id(plan.plan_id),
            version=plan.student_version,
            scope="adapter",
            artifact=artifact,
            source_question_id="distillation",
            statement="distilled student adapter",
        )
        ver = skill_graph.verify(cand.skill_id, cand.version, diversity_required=user_facing, candidate_text=artifact)
        if not ver["passed"]:
            raise ValueError(f"student adapter failed verification: {ver['reasons']}")
        return skill_graph.promote(
            cand.skill_id,
            cand.version,
            applicant=applicant,
            lease_id=plan.lease_id,
            tier=tier,
            checks=ver["checks"],
            approver=approver,
            human_approved=human_approved,
            formal_proof_hash=formal_proof_hash,
            user_facing=user_facing,
        )
