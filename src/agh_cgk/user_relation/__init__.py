"""User relation layer: proactive outreach, emotion rendering, style audits, privacy."""

from .emotion import (
    Appraisal,
    DialoguePlanner,
    EmotionAppraisalResult,
    EmpathyPlanner,
    ExpressionPolicy,
    emotion_from_appraisal,
    expression_policy_for,
)
from .privacy import AuditMode, PrivacyPolicy
from .proactive import ProactiveDecision, ProactiveGovernor
from .renderer import EmotionRenderer, RenderedResponse, humanize, strip_ai_tells
from .style import HumanLikenessScore, HumanLikenessScorer, StyleAuditor, StyleFlag

__all__ = [
    "Appraisal",
    "AuditMode",
    "DialoguePlanner",
    "EmotionAppraisalResult",
    "EmotionRenderer",
    "EmpathyPlanner",
    "ExpressionPolicy",
    "HumanLikenessScore",
    "HumanLikenessScorer",
    "PrivacyPolicy",
    "ProactiveDecision",
    "ProactiveGovernor",
    "RenderedResponse",
    "StyleAuditor",
    "StyleFlag",
    "emotion_from_appraisal",
    "expression_policy_for",
    "humanize",
    "strip_ai_tells",
]
