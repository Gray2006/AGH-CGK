"""Continuous affect state with inertia, decay, contagion and seeded variation.

Models the AI's own affective state as a PAD-style vector (Mehrabian & Russell 1974;
Russell 1980 circumplex): valence/arousal/dominance updated turn by turn from the
appraisal, with emotional inertia and contagion (EmotionIC, Liu et al. 2023,
arXiv:2303.11117), decay toward a persona baseline, and a small bounded drift that
is seeded so runs stay reproducible. Expression selects among varied phrasings based
on state intensity and recently used variants (no fixed sentence).

This is the AI's expression state, not a judgement of the user's feelings. No user
emotion text is stored; only structured numeric state and labels.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from .emotion import Appraisal


@dataclass(frozen=True)
class AffectState:
    valence: float = 0.1  # -1 unpleasant .. +1 pleasant
    arousal: float = 0.45  # 0 calm .. 1 activated
    dominance: float = 0.5  # 0 controlled .. 1 in control
    turn_index: int = 0
    label: str = "calm"
    intensity: float = 0.0
    uncertainty: float = 0.0  # 0 confident .. 1 uncertain

    def to_dict(self) -> dict[str, Any]:
        return {
            "valence": round(self.valence, 4),
            "arousal": round(self.arousal, 4),
            "dominance": round(self.dominance, 4),
            "turn_index": self.turn_index,
            "label": self.label,
            "intensity": round(self.intensity, 4),
            "uncertainty": round(self.uncertainty, 4),
        }


@dataclass(frozen=True)
class PersonaAffect:
    """Stable temperament: baseline and sensitivity of the expression state."""

    baseline_valence: float = 0.1
    baseline_arousal: float = 0.45
    baseline_dominance: float = 0.5
    inertia: float = 0.35  # how much previous state carries over
    contagion: float = 0.3  # how much user affect rubs off
    decay: float = 0.12  # pull back to baseline per turn
    expressiveness: float = 1.0  # scales affect changes
    drift: float = 0.04  # small bounded noise (seeded)
    warmth: float = 0.5  # affects acknowledgement probability


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


_DOMINANCE_BY_AGENCY = {"self": 0.78, "other": 0.42, "circumstance": 0.28}


def appraisal_target(appraisal: Appraisal) -> tuple[float, float, float]:
    """Map an Appraisal to a target (valence, arousal, dominance) point."""
    valence = (appraisal.goal_congruence - 0.5) * 2.4
    arousal = (
        0.35
        + 0.2 * appraisal.certainty
        + 0.35 * (1.0 - appraisal.certainty)
        + 0.2 * appraisal.novelty
        + 0.15 * abs(valence)
    )
    dominance = _DOMINANCE_BY_AGENCY.get(appraisal.agency, 0.45) * (0.5 + 0.5 * appraisal.controllability)
    return _clamp(valence, -1, 1), _clamp(arousal, 0, 1), _clamp(dominance, 0, 1)


def label_for(state: AffectState) -> str:
    """OCC/PAD-flavoured label from PAD + uncertainty (existing label vocabulary).

    PAD mapping (Mehrabian & Russell): anger = -P +A +D; sadness = -P -A -D;
    concern/anxiety = -P +A -D; guilt = -P -A/+A +D. Dominance therefore decides
    whether a negative state reads as anger/frustration or as worry/sadness, which
    keeps circumstance-caused obstacles from turning into anger.
    """
    v, a, d = state.valence, state.arousal, state.dominance
    if v >= 0.35:
        if a >= 0.65:
            return "joy"
        if d >= 0.65:
            return "satisfaction"
        return "gratitude" if state.intensity >= 0.3 else "warm"
    if v <= -0.35:
        if d >= 0.5:
            return "anger" if a >= 0.55 else "guilt"
        if a >= 0.62:
            return "concerned"
        if state.intensity >= 0.25:
            return "sadness"
        return "concerned"
    if state.uncertainty >= 0.55:
        return "curiosity"
    if state.intensity < 0.12:
        return "calm"
    return "neutral"


@dataclass
class AffectDynamics:
    """Stateful turn-by-turn affect update, deterministic when seeded."""

    persona: PersonaAffect = field(default_factory=PersonaAffect)
    state: AffectState = field(default_factory=AffectState)
    history: list[AffectState] = field(default_factory=list)
    seed: int | None = None
    _rng: random.Random = field(default_factory=random.Random, init=False, repr=False)

    def __post_init__(self) -> None:
        initial = AffectState(
            valence=self.persona.baseline_valence,
            arousal=self.persona.baseline_arousal,
            dominance=self.persona.baseline_dominance,
            turn_index=0,
            intensity=0.0,
            uncertainty=0.2,
        )
        self.state = AffectState(
            valence=initial.valence,
            arousal=initial.arousal,
            dominance=initial.dominance,
            turn_index=0,
            intensity=0.0,
            uncertainty=initial.uncertainty,
            label=label_for(initial),
        )
        if self.seed is not None:
            self._rng = random.Random(self.seed)

    def step(
        self,
        appraisal: Appraisal | None,
        *,
        user_valence: float | None = None,
        response_id: str = "",
    ) -> AffectState:
        """Advance one turn using inertia + appraisal + optional contagion + decay."""
        p = self.persona
        s = self.state
        turn = s.turn_index + 1
        if appraisal is not None:
            tv, ta, td = appraisal_target(appraisal)
            target_u = _clamp(1.0 - appraisal.certainty, 0.0, 1.0)
        else:
            tv = s.valence + 0.05
            ta = s.arousal
            td = s.dominance
            target_u = s.uncertainty
        change = _clamp((1.0 - p.inertia) * p.expressiveness, 0.0, 1.0)
        val = s.valence + change * (tv - s.valence)
        aro = s.arousal + change * (ta - s.arousal)
        dom = s.dominance + change * (td - s.dominance)
        if user_valence is not None:
            val = val + p.contagion * (user_valence - val)
        # decay toward temperament baseline
        val = val + p.decay * (p.baseline_valence - val)
        aro = aro + p.decay * (p.baseline_arousal - aro)
        dom = dom + p.decay * (p.baseline_dominance - dom)
        unc = s.uncertainty + change * (target_u - s.uncertainty) + p.decay * (0.2 - s.uncertainty)
        # bounded seeded drift so the same state does not always render identically
        if p.drift > 0:
            if self.seed is not None:
                noise = [self._rng.uniform(-p.drift, p.drift) for _ in range(3)]
            else:
                noise = _seeded_noise(response_id, p.drift)
            val = _clamp(val + noise[0], -1, 1)
            aro = _clamp(aro + noise[1], 0, 1)
            dom = _clamp(dom + noise[2], 0, 1)
        else:
            val, aro, dom = _clamp(val, -1, 1), _clamp(aro, 0, 1), _clamp(dom, 0, 1)
        unc = _clamp(unc, 0.0, 1.0)
        intensity = _clamp(max(abs(val), abs(aro - 0.5) * 1.4, abs(dom - 0.5) * 1.2), 0.0, 1.0)
        new_state = AffectState(
            valence=val,
            arousal=aro,
            dominance=dom,
            turn_index=turn,
            intensity=intensity,
            uncertainty=unc,
        )
        new_state = AffectState(
            valence=new_state.valence,
            arousal=new_state.arousal,
            dominance=new_state.dominance,
            turn_index=turn,
            intensity=intensity,
            uncertainty=unc,
            label=label_for(new_state),
        )
        self.state = new_state
        self.history.append(new_state)
        del self.history[:-12]
        return new_state

    def nudge(
        self, *, valence: float = 0.0, arousal: float = 0.0, dominance: float = 0.0, reason: str = ""
    ) -> AffectState:
        """Small direct push from social feedback (e.g. praise or correction)."""
        s = self.state
        val = _clamp(s.valence + valence, -1, 1)
        aro = _clamp(s.arousal + arousal, 0, 1)
        dom = _clamp(s.dominance + dominance, 0, 1)
        unc = s.uncertainty
        intensity = _clamp(max(abs(val), abs(aro - 0.5) * 1.4, abs(dom - 0.5) * 1.2), 0.0, 1.0)
        new_state = AffectState(
            valence=val,
            arousal=aro,
            dominance=dom,
            turn_index=s.turn_index,
            intensity=intensity,
            uncertainty=unc,
        )
        new_state = AffectState(
            valence=new_state.valence,
            arousal=new_state.arousal,
            dominance=new_state.dominance,
            turn_index=s.turn_index,
            intensity=intensity,
            uncertainty=unc,
            label=label_for(new_state),
        )
        self.state = new_state
        self.history.append(new_state)
        del self.history[:-12]
        return new_state

    def export_state(self) -> dict[str, Any]:
        return {
            "persona": {
                "baseline_valence": self.persona.baseline_valence,
                "baseline_arousal": self.persona.baseline_arousal,
                "baseline_dominance": self.persona.baseline_dominance,
                "inertia": self.persona.inertia,
                "contagion": self.persona.contagion,
                "decay": self.persona.decay,
                "expressiveness": self.persona.expressiveness,
                "drift": self.persona.drift,
                "warmth": self.persona.warmth,
            },
            "state": {
                "valence": self.state.valence,
                "arousal": self.state.arousal,
                "dominance": self.state.dominance,
                "turn_index": self.state.turn_index,
                "label": self.state.label,
                "intensity": self.state.intensity,
                "uncertainty": self.state.uncertainty,
            },
            "history": [
                {
                    "valence": h.valence,
                    "arousal": h.arousal,
                    "dominance": h.dominance,
                    "turn_index": h.turn_index,
                    "label": h.label,
                    "intensity": h.intensity,
                    "uncertainty": h.uncertainty,
                }
                for h in self.history[-12:]
            ],
        }

    @classmethod
    def from_state(cls, data: dict[str, Any], *, seed: int | None = None) -> AffectDynamics:
        persona = PersonaAffect(**(data.get("persona") or {}))
        dyn = cls(persona=persona, seed=seed)
        raw = data.get("state") or {}
        if raw:
            state = AffectState(
                valence=float(raw.get("valence", persona.baseline_valence)),
                arousal=float(raw.get("arousal", persona.baseline_arousal)),
                dominance=float(raw.get("dominance", persona.baseline_dominance)),
                turn_index=int(raw.get("turn_index", 0)),
                label=str(raw.get("label", "calm")),
                intensity=float(raw.get("intensity", 0.0)),
                uncertainty=float(raw.get("uncertainty", 0.2)),
            )
            dyn.state = state
        dyn.history = [
            AffectState(
                valence=float(h.get("valence", 0.0)),
                arousal=float(h.get("arousal", 0.45)),
                dominance=float(h.get("dominance", 0.5)),
                turn_index=int(h.get("turn_index", 0)),
                label=str(h.get("label", "calm")),
                intensity=float(h.get("intensity", 0.0)),
                uncertainty=float(h.get("uncertainty", 0.2)),
            )
            for h in (data.get("history") or [])
        ]
        return dyn

    def tone(self) -> str:
        label = self.state.label
        return {
            "joy": "warm",
            "satisfaction": "warm",
            "gratitude": "warm",
            "warm": "warm",
            "calm": "calm",
            "curiosity": "calm",
            "concerned": "concerned",
            "sadness": "concerned",
            "anger": "serious",
            "guilt": "serious",
            "neutral": "neutral",
        }.get(label, "neutral")

    def acknowledgement_needed(self) -> bool:
        return self.state.valence < 0.15 and self.state.intensity >= 0.2

    def mood(self) -> dict[str, Any]:
        """Rolling mood over recent turns (exponentially weighted mean of valence)."""
        recent = self.history[-6:]
        if not recent:
            return {"mood_label": self.state.label, "mood_valence": self.state.valence, "samples": 0}
        weights = [0.5 ** (len(recent) - 1 - i) for i in range(len(recent))]
        total = sum(weights)
        raw = sum(w * s.valence for w, s in zip(weights, recent, strict=False)) / total
        prev = AffectState(
            valence=raw, arousal=self.persona.baseline_arousal, dominance=self.persona.baseline_dominance
        )
        label = "positive" if raw > 0.25 else ("negative" if raw < -0.25 else "neutral")
        return {
            "mood_label": label,
            "mood_valence": round(raw, 4),
            "samples": len(recent),
            "mood_emotion": label_for(prev),
        }

    def to_dict(self) -> dict[str, Any]:
        prev = self.history[-2] if len(self.history) >= 2 else None
        return {
            "state": self.state.to_dict(),
            "blend": blend(self.state, prev),
            "mood": self.mood(),
            "baseline": {
                "valence": self.persona.baseline_valence,
                "arousal": self.persona.baseline_arousal,
                "dominance": self.persona.baseline_dominance,
            },
            "turns": self.state.turn_index,
        }


def blend(state: AffectState, previous: AffectState | None = None) -> dict[str, float]:
    """Multi-dimensional emotion blend from PAD + transition (secondary emotions).

    Returns a dict of weights in [0, 1] for a few secondary/relational emotions that
    sit alongside the primary label: relief (negative -> positive), disappointment
    (positive -> negative), frustration (stuck low-control negative), anticipation
    (uncertain positive), tenderness (warmth with low arousal).
    """
    out: dict[str, float] = {}
    v, a, d = state.valence, state.arousal, state.dominance
    prev = previous.valence if previous else v
    out["relief"] = _clamp((v - 0.2) * 2.0, 0, 1) * _clamp(prev * -2.0, 0, 1)
    out["disappointment"] = _clamp((-v - 0.2) * 2.0, 0, 1) * _clamp(prev * 2.0, 0, 1)
    out["frustration"] = _clamp(-v, 0, 1) * _clamp(1.0 - d, 0, 1) * _clamp(a * 1.5, 0, 1)
    out["anticipation"] = _clamp(state.uncertainty, 0, 1) * _clamp(v * 2.0 + 0.3, 0, 1)
    out["tenderness"] = _clamp(v * 1.5 + 0.3, 0, 1) * _clamp(1.0 - a, 0, 1)
    out["gratitude"] = _clamp(v * 1.5, 0, 1) * _clamp(1.0 - d * 0.5, 0, 1)
    return {k: round(_clamp(val, 0, 1), 4) for k, val in out.items() if val > 0.05}


def _seeded_noise(key: str, scale: float) -> list[float]:
    import hashlib

    if not key:
        return [0.0, 0.0, 0.0]
    digest = hashlib.sha256(key.encode("utf-8")).digest()
    return [((digest[i] / 255.0) * 2.0 - 1.0) * scale for i in range(3)]
