"""Question ledger: open -> searching -> hypothesis -> closed | abandoned."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ..adapters.agh_adapter import BudgetVector
from ..events.clock import Clock, SystemClock

TRIGGERS = ("uncertainty", "conflict", "coverage_gap", "flag", "curiosity")


class QuestionState(StrEnum):
    OPEN = "open"
    SEARCHING = "searching"
    HYPOTHESIS = "hypothesis"
    CLOSED = "closed"
    ABANDONED = "abandoned"


class InvalidTransition(Exception):
    pass


@dataclass
class Question:
    question_id: str
    trigger: str
    question: str
    expected_info_gain: float
    exploration_budget: BudgetVector
    state: QuestionState = QuestionState.OPEN
    spent: BudgetVector = field(default_factory=BudgetVector)
    search_ids: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    hypothesis_ids: list[str] = field(default_factory=list)
    resolution: str | None = None
    summary: str | None = None

    def remaining_exploration(self) -> BudgetVector:
        return BudgetVector(
            compute_units=max(0.0, self.exploration_budget.compute_units - self.spent.compute_units),
            wall_ms=max(0, self.exploration_budget.wall_ms - self.spent.wall_ms),
            usd=max(0.0, self.exploration_budget.usd - self.spent.usd),
        )


@dataclass
class QuestionLedger:
    clock: Clock | None = None
    _questions: dict[str, Question] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        self.clock = self.clock or SystemClock()

    def create(
        self,
        *,
        question_id: str,
        trigger: str,
        question: str,
        expected_info_gain: float,
        exploration_budget: BudgetVector,
    ) -> Question:
        if trigger not in TRIGGERS:
            raise ValueError(f"unknown trigger: {trigger}")
        if not 0.0 <= expected_info_gain <= 1.0:
            raise ValueError("expected_info_gain must be within [0, 1]")
        if question_id in self._questions:
            raise ValueError(f"duplicate question_id: {question_id}")
        if question.strip() == "":
            raise ValueError("question must not be blank")
        q = Question(
            question_id=question_id,
            trigger=trigger,
            question=question,
            expected_info_gain=expected_info_gain,
            exploration_budget=exploration_budget,
        )
        self._questions[question_id] = q
        return q

    def get(self, question_id: str) -> Question:
        if question_id not in self._questions:
            raise KeyError(f"unknown question: {question_id}")
        return self._questions[question_id]

    def all(self) -> list[Question]:
        return list(self._questions.values())

    def _advance(self, q: Question, target: QuestionState, allowed: set[QuestionState]) -> None:
        if q.state not in allowed:
            raise InvalidTransition(f"{q.question_id}: {q.state.value} -> {target.value} not allowed")
        q.state = target

    def start_search(self, question_id: str, search_id: str) -> Question:
        q = self.get(question_id)
        if q.state == QuestionState.OPEN:
            q.state = QuestionState.SEARCHING
        elif q.state != QuestionState.SEARCHING:
            raise InvalidTransition(f"{question_id}: cannot search from {q.state.value}")
        if search_id not in q.search_ids:
            q.search_ids.append(search_id)
        return q

    def charge_exploration(self, question_id: str, actual: BudgetVector) -> BudgetVector:
        """Add actual exploration spend; returns remaining. Never allows the question overrun silently."""
        q = self.get(question_id)
        remaining = q.remaining_exploration()
        if not actual.le(remaining):
            raise PermissionError(f"question {question_id} exploration budget exceeded")
        q.spent = q.spent + actual
        return q.remaining_exploration()

    def add_evidence(self, question_id: str, evidence_id: str) -> None:
        q = self.get(question_id)
        if q.state in (QuestionState.CLOSED, QuestionState.ABANDONED):
            raise InvalidTransition(f"{question_id}: question is {q.state.value}")
        if evidence_id not in q.evidence_refs:
            q.evidence_refs.append(evidence_id)

    def propose_hypothesis(self, question_id: str, hypothesis_id: str) -> Question:
        q = self.get(question_id)
        if q.state in (QuestionState.CLOSED, QuestionState.ABANDONED):
            raise InvalidTransition(f"{question_id}: question is {q.state.value}")
        q.state = QuestionState.HYPOTHESIS
        if hypothesis_id not in q.hypothesis_ids:
            q.hypothesis_ids.append(hypothesis_id)
        return q

    def close(
        self,
        question_id: str,
        *,
        resolution: str,
        summary: str,
        evidence_refs: list[str] | None = None,
    ) -> Question:
        if resolution not in ("answered", "abandoned", "merged"):
            raise ValueError(f"unknown resolution: {resolution}")
        q = self.get(question_id)
        if q.state in (QuestionState.CLOSED, QuestionState.ABANDONED):
            raise InvalidTransition(f"{question_id}: already {q.state.value}")
        if resolution == "answered" and not (evidence_refs or q.evidence_refs):
            raise InvalidTransition(f"{question_id}: cannot close as answered without evidence")
        q.state = QuestionState.ABANDONED if resolution == "abandoned" else QuestionState.CLOSED
        q.resolution = resolution
        q.summary = summary
        if evidence_refs:
            for ref in evidence_refs:
                if ref not in q.evidence_refs:
                    q.evidence_refs.append(ref)
        return q

    def snapshot(self) -> dict[str, Any]:
        return {
            q.question_id: {
                "state": q.state.value,
                "trigger": q.trigger,
                "expected_info_gain": q.expected_info_gain,
                "spent": q.spent.model_dump(),
                "remaining": q.remaining_exploration().model_dump(),
                "evidence_refs": list(q.evidence_refs),
            }
            for q in self._questions.values()
        }
