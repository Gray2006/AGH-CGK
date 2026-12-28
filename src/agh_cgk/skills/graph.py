"""Skill graph with replay/contract checks, governance gate, UpdateLease and rollback."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from ..adapters.agh_adapter import sha256_hex
from ..governance.gate import GovernanceGate
from ..leases.lease import LeaseDenied, UpdateLeaseManager
from .diversity import DiversityGate, DiversityReport


class SkillRejected(Exception):
    def __init__(self, skill_id: str, version: str, reason: str) -> None:
        super().__init__(f"skill {skill_id}@{version} rejected: {reason}")
        self.skill_id = skill_id
        self.version = version
        self.reason = reason


@dataclass
class SkillCandidate:
    skill_id: str
    version: str
    parent_version: str | None
    scope: str
    artifact: str
    artifact_hash: str
    source_question_id: str
    statement: str = ""
    status: str = "candidate"
    outcomes: dict[str, bool] = field(default_factory=dict, repr=False)
    verified_checks: dict[str, bool] = field(default_factory=dict)

    def to_event_payload(self) -> dict[str, Any]:
        return {
            "skill_id": self.skill_id,
            "version": self.version,
            "parent_version": self.parent_version,
            "scope": self.scope,
            "artifact_hash": self.artifact_hash,
            "source_question_id": self.source_question_id,
        }


@dataclass
class Skill:
    skill_id: str
    versions: dict[str, SkillCandidate] = field(default_factory=dict)
    active_version: str | None = None
    history: list[str] = field(default_factory=list)
    pending_recheck: bool = False

    def artifact(self, version: str | None = None) -> str:
        v = version or self.active_version
        if v is None:
            raise SkillRejected(self.skill_id, "none", "no active version")
        return self.versions[v].artifact


@dataclass
class SkillGraph:
    """Skill versions with promotion gates. Promotion is only possible through a valid UpdateLease."""

    governance: GovernanceGate
    leases: UpdateLeaseManager
    diversity: DiversityGate = field(default_factory=DiversityGate)
    replay_checker: Callable[[SkillCandidate], bool] | None = None
    contract_checker: Callable[[SkillCandidate], bool] | None = None
    _skills: dict[str, Skill] = field(default_factory=dict, init=False, repr=False)

    def candidate(
        self,
        *,
        skill_id: str,
        version: str,
        scope: str,
        artifact: str,
        source_question_id: str,
        statement: str = "",
    ) -> SkillCandidate:
        skill = self._skills.setdefault(skill_id, Skill(skill_id=skill_id))
        parent = skill.active_version
        if version in skill.versions:
            raise SkillRejected(skill_id, version, "version already exists")
        cand = SkillCandidate(
            skill_id=skill_id,
            version=version,
            parent_version=parent,
            scope=scope,
            artifact=artifact,
            artifact_hash=sha256_hex({"artifact": artifact}),
            source_question_id=source_question_id,
            statement=statement,
        )
        skill.versions[version] = cand
        return cand

    def verify(
        self,
        skill_id: str,
        version: str,
        *,
        replay_ok: bool | None = None,
        contract_ok: bool | None = None,
        diversity_required: bool = False,
        candidate_text: str | None = None,
    ) -> dict[str, Any]:
        skill = self._skills[skill_id]
        cand = skill.versions[version]
        if cand.status in ("promoted", "rolled_back", "invalidated"):
            raise SkillRejected(skill_id, version, "historical candidate is immutable")
        try:
            replay = replay_ok is not False and (self.replay_checker(cand) if self.replay_checker else True)
            contract = contract_ok is not False and (self.contract_checker(cand) if self.contract_checker else True)
        except Exception:
            replay = contract = False
        # Diversity is always measured so a later user-facing promotion cannot
        # rely on a stale `checks.diversity=True` from a non-user-facing verify.
        report: DiversityReport = self.diversity.check(candidate_text if candidate_text is not None else cand.artifact)
        diversity_ok = report.passed
        passed = bool(replay and contract and (diversity_ok or not diversity_required))
        metrics = report.to_dict()
        cand.status = "verified" if passed else "rejected"
        cand.verified_checks = {"replay": bool(replay), "contract": bool(contract), "diversity": bool(diversity_ok)}
        return {
            "passed": passed,
            "checks": {"replay": bool(replay), "contract": bool(contract), "diversity": bool(diversity_ok)},
            "metrics": metrics,
            "reasons": list(report.reasons),
        }

    def promote(
        self,
        skill_id: str,
        version: str,
        *,
        applicant: str,
        lease_id: str,
        tier: str,
        checks: dict[str, bool],
        approver: str = "system:cgk-verifier",
        human_approved: bool = False,
        formal_proof_hash: str | None = None,
        user_facing: bool = False,
        change: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        skill = self._skills.get(skill_id)
        if skill is None or version not in skill.versions:
            raise SkillRejected(skill_id, version, "unknown candidate")
        cand = skill.versions[version]
        if cand.status != "verified":
            raise SkillRejected(skill_id, version, "candidate not verified")
        if not checks.get("replay") or not checks.get("contract"):
            raise SkillRejected(skill_id, version, "replay and contract checks must pass before promotion")
        if user_facing and not (checks.get("diversity") and cand.verified_checks.get("diversity")):
            raise SkillRejected(skill_id, version, "diversity gate required for user-facing skill")
        try:
            lease = self.leases.validate_for_use(
                lease_id,
                agent_id=applicant,
                scope=cand.scope,
                candidate_ref=f"{skill_id}@{version}",
                change=change,
            )
        except LeaseDenied as exc:
            raise SkillRejected(skill_id, version, f"lease:{exc.code}") from exc
        if lease.tier != tier:
            raise SkillRejected(skill_id, version, "tier does not match lease")
        decision = self.governance.decide(
            scope=cand.scope,
            applicant=applicant,
            approver=approver,
            human_approved=human_approved,
            formal_proof_hash=formal_proof_hash,
            checks_passed=bool(checks.get("replay") and checks.get("contract")),
            user_facing=user_facing,
        )
        if not decision["allowed"]:
            raise SkillRejected(skill_id, version, f"governance:{decision['reason']}")
        rollback_point = lease.rollback_point
        previous = skill.active_version
        skill.active_version = version
        cand.status = "promoted"
        skill.history.append(version)
        skill.pending_recheck = not bool(checks.get("diversity"))
        self.leases.settle(lease_id, "applied")
        return {
            "skill_id": skill_id,
            "version": version,
            "previous": previous,
            "rollback_point": rollback_point,
            "tier": decision["tier"],
            "lease_id": lease_id,
        }

    def promote_conditional(
        self,
        skill_id: str,
        version: str,
        *,
        applicant: str,
        lease_id: str,
        tier: str,
        checks: dict[str, bool],
        approver: str = "system:cgk-verifier",
        human_approved: bool = False,
        formal_proof_hash: str | None = None,
        user_facing: bool = False,
        change: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Promote when replay/contract pass but diversity is still being checked.

        The candidate goes live with pending_recheck=True; recheck() must later
        pass or the skill rolls back to the previous version.
        """
        combined = dict(checks)
        combined["diversity"] = True
        result = self.promote(
            skill_id,
            version,
            applicant=applicant,
            lease_id=lease_id,
            tier=tier,
            checks=combined,
            approver=approver,
            human_approved=human_approved,
            formal_proof_hash=formal_proof_hash,
            user_facing=False,
            change=change,
        )
        skill = self._skills[skill_id]
        skill.pending_recheck = True
        skill.versions[version].verified_checks["diversity"] = bool(checks.get("diversity"))
        result["pending_recheck"] = True
        return result

    def recheck(self, skill_id: str, *, candidate_text: str | None = None) -> dict[str, Any]:
        """Finish an async diversity re-check; rollback on failure."""
        skill = self._skills.get(skill_id)
        if skill is None or skill.active_version is None:
            raise SkillRejected(skill_id, "none", "no active skill to recheck")
        cand = skill.versions[skill.active_version]
        report = self.diversity.check(candidate_text if candidate_text is not None else cand.artifact)
        if report.passed:
            skill.pending_recheck = False
            return {"skill_id": skill_id, "version": skill.active_version, "recheck_passed": True}
        rollback = self.rollback(skill_id, reason="async diversity recheck failed")
        skill.pending_recheck = False
        return {
            "skill_id": skill_id,
            "version": rollback["from_version"],
            "recheck_passed": False,
            "rollback": rollback,
        }

    def rollback(self, skill_id: str, *, to_version: str | None = None, reason: str = "") -> dict[str, Any]:
        skill = self._skills.get(skill_id)
        if skill is None or skill.active_version is None:
            raise SkillRejected(skill_id, "none", "no active skill to roll back")
        from_version = skill.active_version
        target = to_version or skill.versions[from_version].parent_version
        if target is None or target not in skill.versions:
            raise SkillRejected(skill_id, from_version, "no rollback target available")
        if (
            target == from_version
            or skill.versions[target].status not in ("promoted", "rolled_back")
            or target not in skill.history
        ):
            raise SkillRejected(skill_id, target, "invalid rollback target")
        skill.versions[target].status = "promoted"
        skill.pending_recheck = False
        skill.active_version = target
        skill.versions[from_version].status = "rolled_back"
        skill.history.append(f"rollback:{from_version}->{target}")
        return {"skill_id": skill_id, "from_version": from_version, "to_version": target, "reason": reason}

    def get(self, skill_id: str) -> Skill:
        return self._skills[skill_id]

    def has_version(self, skill_id: str, version: str) -> bool:
        return skill_id in self._skills and version in self._skills[skill_id].versions

    aliases: dict[str, tuple[str, ...]] = field(default_factory=dict, kw_only=True)
    local_similarity: Callable[[str, str], float] | None = field(default=None, kw_only=True)

    def relevant(self, query: str) -> list[SkillCandidate]:
        import re

        text = query.casefold()
        matches = []
        ranked = []
        for skill in self._skills.values():
            key = skill.skill_id.split(":")[-1].replace("-", " ").casefold()
            if not key or len(key) < 2 or not skill.active_version or skill.pending_recheck:
                continue
            cand = skill.versions[skill.active_version]
            names = [key, *self.aliases.get(skill.skill_id, ())]
            if key == "queue" and re.search(r"\bFIFO\b", cand.artifact):
                names.extend(("fifo", "先进先出"))

            def matches_name(name):
                name = name.strip().casefold()
                return len(name) >= 2 and (
                    name in text
                    if re.search("[一-鿿]", name)
                    else bool(re.search(r"(?<![a-z0-9_])" + re.escape(name) + r"(?![a-z0-9_])", text))
                )

            if cand.scope != "skill" or cand.status != "promoted":
                continue
            if any(map(matches_name, names)):
                matches.append(cand)
            elif self.local_similarity and text.strip():
                try:
                    score = self.local_similarity(query, cand.artifact)
                except Exception:
                    continue
                if type(score) in (int, float) and 0 <= score <= 1:
                    ranked.append((score, cand))
        if not matches and ranked:
            ranked.sort(key=lambda pair: -pair[0])
            if ranked[0][0] >= 0.86 and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= 0.12):
                matches.append(ranked[0][1])
        return sorted(matches, key=lambda c: -len(c.skill_id))[:2]

    def active(self, skill_id: str) -> SkillCandidate | None:
        skill = self._skills.get(skill_id)
        if skill is None or skill.active_version is None:
            return None
        return skill.versions[skill.active_version]
