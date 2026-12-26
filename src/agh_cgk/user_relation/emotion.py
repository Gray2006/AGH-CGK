"""Appraisal-based emotion simulation (OCC / Scherer CPM) for the response side.

A structured appraisal vector (goal congruence, agency, certainty, controllability,
novelty, normative compatibility) maps to a small set of OCC-style emotion labels
and to an expression policy. Emotion here is about *how to say things*, never about
scoring or judging the user's feelings; user emotion content is not stored raw.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Appraisal:
    """Structured appraisal dimensions, each in [0, 1] or a discrete label."""

    goal_congruence: float = 0.5  # 0 threat/obstacle, 1 confluence
    agency: str = "circumstance"  # self | other | circumstance
    certainty: float = 0.5  # 0 uncertain, 1 certain
    controllability: float = 0.5  # 0 uncontrollable, 1 controllable
    novelty: float = 0.0
    normative: float = 0.0  # 0 neutral, 1 praiseworthy, -1 blameworthy

    def to_dict(self) -> dict[str, Any]:
        return {
            "goal_congruence": self.goal_congruence,
            "agency": self.agency,
            "certainty": self.certainty,
            "controllability": self.controllability,
            "novelty": self.novelty,
            "normative": self.normative,
        }


@dataclass(frozen=True)
class EmotionAppraisalResult:
    label: str
    intensity: float
    policy: ExpressionPolicy
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "label": self.label,
            "intensity": round(self.intensity, 4),
            "reason": self.reason,
            "policy": self.policy.to_dict(),
        }


def emotion_from_appraisal(appraisal: Appraisal) -> EmotionAppraisalResult:
    """Map an appraisal to an OCC-style label and expression policy.

    The mapping is deliberately simple and auditable; intensity encodes
    confidence about the appraisal, not about the user's feelings.
    """
    g = appraisal.goal_congruence
    intensity = max(0.0, min(1.0, abs(g - 0.5) * 2.0 * (0.5 + 0.5 * appraisal.certainty)))
    if g >= 0.65:
        if appraisal.normative > 0.5:
            label, reason = "gratitude", "goal confluence with praiseworthy action"
        elif appraisal.agency == "other":
            label, reason = "joy", "goal confluence attributed to another"
        else:
            label, reason = "satisfaction", "goal confluence attributed to self"
    elif g <= 0.35:
        if appraisal.agency == "self":
            label, reason = "guilt", "goal obstruction attributed to self"
        elif appraisal.agency == "other" and appraisal.certainty >= 0.6:
            label, reason = "anger", "goal obstruction attributed to another, certain"
        elif appraisal.controllability < 0.4:
            label, reason = "sadness", "goal obstruction, low controllability"
        else:
            label, reason = "concern", "goal obstruction with some uncertainty"
    else:
        if appraisal.novelty >= 0.7:
            label, reason = "surprise", "neutral congruence with high novelty"
        elif appraisal.certainty < 0.35:
            label, reason = "curiosity", "neutral congruence, low certainty"
        else:
            label, reason = "calm", "neutral appraisal"
    policy = expression_policy_for(label, intensity)
    return EmotionAppraisalResult(label=label, intensity=intensity, policy=policy, reason=reason)


@dataclass(frozen=True)
class ExpressionPolicy:
    """How to render, not what to reason. Maps to EmotionRenderer labels/styles."""

    tone: str = "neutral"  # warm | calm | serious | caring | concerned | neutral
    pace: str = "normal"  # short | normal | gentle
    acknowledgement: bool = False  # validate the user's experience before content
    ask_clarifying: bool = False
    avoid: tuple[str, ...] = ()
    boundary_note: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tone": self.tone,
            "pace": self.pace,
            "acknowledgement": self.acknowledgement,
            "ask_clarifying": self.ask_clarifying,
            "avoid": list(self.avoid),
            "boundary_note": self.boundary_note,
        }


def expression_policy_for(label: str, intensity: float) -> ExpressionPolicy:
    policies: dict[str, ExpressionPolicy] = {
        "joy": ExpressionPolicy(tone="warm", pace="short", acknowledgement=False),
        "satisfaction": ExpressionPolicy(tone="warm", pace="normal"),
        "gratitude": ExpressionPolicy(tone="warm", pace="normal"),
        "calm": ExpressionPolicy(tone="calm", pace="normal"),
        "curiosity": ExpressionPolicy(tone="calm", pace="normal", ask_clarifying=True),
        "surprise": ExpressionPolicy(tone="neutral", pace="short"),
        "concern": ExpressionPolicy(
            tone="concerned", pace="gentle", acknowledgement=True, avoid=("dismissive", "toxic_positivity")
        ),
        "sadness": ExpressionPolicy(
            tone="concerned", pace="gentle", acknowledgement=True, avoid=("toxic_positivity", "quick_fix")
        ),
        "anger": ExpressionPolicy(tone="serious", pace="normal", acknowledgement=True, avoid=("blame", "escalation")),
        "guilt": ExpressionPolicy(tone="serious", pace="normal", avoid=("self_punishment", "excuses")),
    }
    policy = policies.get(label, ExpressionPolicy())
    if intensity >= 0.75 and label in ("concern", "sadness", "anger"):
        policy = ExpressionPolicy(
            tone=policy.tone,
            pace="gentle",
            acknowledgement=True,
            ask_clarifying=policy.ask_clarifying,
            avoid=policy.avoid,
            boundary_note=policy.boundary_note or "High intensity: acknowledge first, offer options, do not push.",
        )
    return policy


EMPATHY_STRATEGIES: tuple[tuple[str, str, str], ...] = (
    ("question", "ask an open question about the situation", "what happened with ...?"),
    ("restatement", "paraphrase what the user said", "so you're saying ..."),
    ("self_disclosure", "share a relevant, bounded personal note from the AI persona", "i've seen this kind of ..."),
    ("tenderness", "offer gentle warmth without overclaiming", "that sounds heavy"),
    ("affirmation", "affirm the user's effort or feeling", "you've been carrying a lot"),
    ("suggestion", "offer one concrete option, not a demand", "one small step could be ..."),
)


class EmotionAppraiser:
    """Thin stateless wrapper so callers share one appraisal entry point."""

    def appraise(self, appraisal: Appraisal) -> EmotionAppraisalResult:
        return emotion_from_appraisal(appraisal)


@dataclass
class EmpathyPlanner:
    """Select an ESConv-style strategy (Liu et al. 2021) without judging the user."""

    def plan(self, appraisal: Appraisal) -> dict[str, Any]:
        result = emotion_from_appraisal(appraisal)
        strategy = _choose_strategy(result.label, appraisal)
        return {
            "emotion": result.to_dict(),
            "strategy": strategy[0],
            "strategy_description": strategy[1],
            "example_move": strategy[2],
        }


def _choose_strategy(label: str, appraisal: Appraisal) -> tuple[str, str, str]:
    by_label = {
        "sadness": 0,
        "concern": 0,
        "anger": 1,
        "guilt": 2,
        "curiosity": 0,
        "joy": 4,
        "satisfaction": 4,
        "gratitude": 4,
        "surprise": 1,
        "calm": 5,
    }
    index = by_label.get(label, 5)
    if appraisal.controllability < 0.35 and label in ("sadness", "concern"):
        index = 4  # affirm effort; do not push a fix
    return EMPATHY_STRATEGIES[index]


@dataclass
class DialoguePlanner:
    """Structured dialogue move plan for one reply (what to do before wording it)."""

    def plan(
        self,
        *,
        intent: str,
        appraisal: Appraisal | None = None,
        persona_signals: list[dict[str, Any]] | None = None,
        max_sentences: int = 4,
    ) -> dict[str, Any]:
        empathy = EmpathyPlanner().plan(appraisal) if appraisal is not None else None
        moves: list[dict[str, Any]] = []
        if empathy is not None:
            moves.append(
                {"move": "acknowledge", "strategy": empathy["strategy"], "note": empathy["strategy_description"]}
            )
        moves.append({"move": "answer", "intent": intent})
        if empathy is not None and empathy["emotion"]["policy"]["ask_clarifying"]:
            moves.append({"move": "clarify", "question": "one specific question"})
        plan = {
            "intent": intent,
            "moves": moves,
            "max_sentences": max_sentences,
            "persona_hints": [s.get("attribute") for s in (persona_signals or [])],
        }
        if empathy is not None:
            plan["emotion"] = empathy["emotion"]
        return plan


# Match longest cues first so "不开心" is not counted again as "开心".
_NEGATIVE = (
    "难过",
    "难受",
    "崩溃",
    "好烦",
    "烦躁",
    "烦了",
    "心累",
    "疲惫",
    "难熬",
    "撑不下去",
    "压抑",
    "失眠",
    "烦死",
    "很烦",
    "心烦",
    "气死",
    "生气",
    "绝望",
    "焦虑",
    "害怕",
    "委屈",
    "孤独",
    "好累",
    "很累",
    "累了",
    "累死",
    "撑不住",
    "失败",
    "挂了",
    "被裁",
    "吵架",
    "哭了",
    "糟糕",
    "失落",
    "失望",
    "内耗",
    "紧张",
    "担心",
    "沮丧",
    "还是不行",
)
_POSITIVE = (
    "开心",
    "高兴",
    "满意",
    "兴奋",
    "轻松多了",
    "太好了",
    "成功",
    "通过了",
    "全绿",
    "搞定",
    "谢谢",
    "喜欢",
    "期待",
    "爽",
    "真棒",
    "不错",
    "松了口气",
    "松了一口气",
    "终于好了",
    "终于过了",
)
_HIGH_AROUSAL = ("气死", "崩溃", "吵架", "着急", "慌", "兴奋")
_LOW_CONTROL = ("没办法", "只能", "被迫", "不得不", "无助", "控制不了")
_CUES = re.compile("|".join(sorted((*_NEGATIVE, *_POSITIVE), key=len, reverse=True)))
_NEGATION = re.compile(r"(?:并不|不是|不再|没有|没|不|(?<!特)别)(?:那么|怎么|太|很|再|真|觉得|感到)?$")
_DEFINITION = re.compile(r"^(?:请问|我想知道)?(?:什么是|解释一下|.{1,16}(?:是什么意思|什么意思|是什么|怎么理解|是啥))")


def _cues(text: str) -> list[float]:
    values: list[float] = []
    for clause in re.split(r"[，。！？,!?；;\n]|但是|不过|其实|而是|可是|但", text or ""):
        clause = clause.strip()
        if not clause or _DEFINITION.match(clause):
            continue
        current = []
        negated = False
        for match in _CUES.finditer(clause):
            positive = match[0] in _POSITIVE
            before = clause[: match.start()]
            if _NEGATION.search(before):
                # Absence of distress needn't imply joy.
                if not positive or before.endswith(("不是不", "没有不")):
                    negated = True
                    continue
                positive = False
            if match[0] == "谢谢" and (values or current):
                continue
            strength = 0.75
            if re.search(r"(?:有点|有些|一点点|稍微|略微)$", before):
                strength = 0.5
            elif match[0] in ("崩溃", "绝望", "撑不下去", "太好了") or re.search(
                r"(?:非常|特别|超级|极其|太)$", before
            ):
                strength = 0.95
            current.append(strength if positive else -strength)
        if current or negated:
            # Later evidence, especially after a contrast, describes the present.
            values = current
    return values


def infer_appraisal(text: str) -> Appraisal:
    """A conversational cue, not a diagnosis. Avoid attributing blame by default."""
    values = _cues(text)
    score = sum(values)
    g = 0.5
    if score:
        g += max(-0.4, min(0.4, 0.4 * score))
    return Appraisal(
        goal_congruence=g,
        agency="circumstance",
        certainty=0.7 if values else 0.4,
        controllability=0.2 if any(w in text for w in _LOW_CONTROL) else 0.5,
        novelty=0.35 if values and any(w in text for w in _HIGH_AROUSAL) else 0.2,
    )


def infer_user_valence(text: str) -> float:
    """Rough valence cue for affect contagion (-1..1, 0 = neutral)."""
    values = _cues(text)
    return sum(values) / len(values) if values else 0.0


# Distinguish conversational cues from the assistant's own simulated affect.
# Multiple cues may coexist. These labels are never stored as user diagnoses.
_USER_EMOTION_PATTERNS = {
    "anger": r"生气|愤怒|气死|恼火|angry|furious",
    "anxiety": r"焦虑|紧张|担心|害怕|anxious|worried|nervous",
    "sadness": r"难过|悲伤|失落|委屈|sad|upset",
    "joy": r"开心|高兴|喜悦|兴奋|happy|excited",
    "relief": r"松了口气|如释重负|relieved",
}


def infer_emotion_cues(text: str) -> tuple[str, ...]:
    """Tentative, local cues; avoid negated or definitional mentions."""
    cues: list[str] = []
    for clause in re.split(r"[，。！？,!?；;\n]|但是|不过|可是", text):
        if _DEFINITION.match(clause.strip()):
            continue
        for label, pattern in _USER_EMOTION_PATTERNS.items():
            for match in re.finditer(pattern, clause, re.I):
                prefix = clause[: match.start()]
                if (
                    label not in cues
                    and not _NEGATION.search(prefix)
                    and not re.search(r"(?:not|never|no longer)\s+$", prefix, re.I)
                ):
                    cues.append(label)
    return tuple(cues)
