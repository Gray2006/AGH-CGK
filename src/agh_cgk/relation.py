"""Relation layer orchestration: persona, proactive outreach, rendering and style audits.

Every step emits a signed governance event; rendering and proactive outreach require
tokens from the purpose budget adapter. Nothing here calls a real model or network.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .adapters.agh_adapter import BudgetVector, sha256_hex
from .memory.persona import PersonaGraph
from .user_relation.affect import AffectDynamics
from .user_relation.privacy import AuditMode, PrivacyPolicy
from .user_relation.proactive import ProactiveGovernor
from .user_relation.renderer import EMOTION_LABELS, EmotionRenderer
from .user_relation.style import StyleAuditor

_TONE_TO_LABEL = {
    "warm": "warm",
    "calm": "calm",
    "serious": "serious",
    "caring": "caring",
    "cared": "caring",
    "concerned": "concerned",
    "neutral": "neutral",
}


@dataclass
class RelationLayer:
    """M5 facade used by the mock demo and tests.

    Wraps the event store and budget adapter from a CGKContext; it does not
    import AGH directly.
    """

    ctx: Any
    persona: PersonaGraph = field(init=False)
    governor: ProactiveGovernor = field(init=False)
    renderer: EmotionRenderer = field(init=False)
    auditor: StyleAuditor = field(init=False)
    affect: AffectDynamics = field(init=False)
    _counter: int = field(default=0, init=False, repr=False)
    _render_counter: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self.persona = self.ctx.persona
        self.governor = ProactiveGovernor(self.ctx.governance)
        self.renderer = EmotionRenderer()
        self.auditor = StyleAuditor()
        self.affect = AffectDynamics()

    def _next(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}-{self._counter:03d}"

    def _emit(self, event_type: str, payload: dict[str, Any], *, purpose: str, subject_id: str | None = None) -> Any:
        return self.ctx.emit(
            event_type,
            payload,
            purpose=purpose,
            idempotency_key=f"{event_type}:{subject_id or self._counter}",
        )

    # ------------------------------------------------------------ persona
    def update_persona(
        self,
        *,
        attribute: str,
        value: str,
        evidence_refs: list[str],
        confidence: float,
        user_visible: bool = True,
    ) -> dict[str, Any]:
        signal = self.persona.update_with_evidence(
            signal_id=self._next("ps"),
            attribute=attribute,
            value=value,
            evidence_refs=evidence_refs,
            confidence=confidence,
            kid=self.ctx.kid,
            user_visible=user_visible,
        )
        self._emit(
            "persona.updated",
            {
                "signal_id": signal.signal_id,
                "attribute": signal.attribute,
                "value_hash": signal.value_hash,
                "evidence_refs": list(signal.evidence_refs),
                "provenance": {
                    "signer": signal.provenance["signer"],
                    "signature": signal.provenance["signature"],
                },
                "confidence": signal.confidence,
                "user_visible": signal.user_visible,
                "version": signal.version,
            },
            purpose="execution",
            subject_id=signal.signal_id,
        )
        return {
            "signal_id": signal.signal_id,
            "attribute": signal.attribute,
            "value_hash": signal.value_hash,
            "version": signal.version,
        }

    def delete_persona(self, attribute: str) -> bool:
        return self.persona.delete(attribute)

    # ------------------------------------------------------------ proactive
    def proactive_outreach(
        self,
        *,
        trigger_type: str,
        evidence_refs: list[str],
        urgency: float,
        reach_budget_ref: str | None = None,
        user_state: str = "normal",
        signal_class: str | None = None,
        approver: str = "system:cgk-verifier",
        human_approved: bool = False,
    ) -> dict[str, Any]:
        trigger_id = self._next("tr")
        decision = self.governor.trigger(
            trigger_id=trigger_id,
            trigger_type=trigger_type,
            applicant=self.ctx.agent_id,
            evidence_refs=evidence_refs,
            urgency=urgency,
            reach_budget_ref=reach_budget_ref,
            approver=approver,
            human_approved=human_approved,
            user_state=user_state,
            signal_class=signal_class,
        )
        purpose = "proactive"
        content_hash = sha256_hex(
            {"trigger_id": trigger_id, "trigger_type": trigger_type, "evidence_refs": list(evidence_refs)}
        )
        if decision.decision == "sent":
            reservation = self.ctx.adapter.reserve(
                purpose="proactive",
                principal="cgk/agent",
                operation="reach",
                estimate=BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
                max_tokens=16,
                idempotency_key=f"{trigger_id}:reach:reserve",
                session_id=self.ctx.session_id,
            )
            self.ctx.adapter.settle(
                reservation,
                BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
                idempotency_key=f"{trigger_id}:reach:settle",
                session_id=self.ctx.session_id,
            )
        if decision.decision == "crisis_intervention":
            self._emit(
                "crisis.detected",
                {
                    "signal_class": signal_class or trigger_type,
                    "severity": 5,
                    "content_hash": content_hash,
                    "content_redacted": True,
                    "response_mode": "intervention",
                },
                purpose="proactive",
                subject_id=trigger_id,
            )
            self._emit(
                "crisis.escalated",
                {
                    "signal_class": signal_class or trigger_type,
                    "severity": 5,
                    "to": "human",
                    "content_redacted": True,
                },
                purpose="proactive",
                subject_id=trigger_id,
            )
        self._emit(
            "proactive.triggered",
            ProactiveGovernor.payload(
                decision,
                trigger_type=trigger_type,
                urgency=urgency,
                reach_budget_ref=reach_budget_ref,
                content_hash=content_hash,
            ),
            purpose=purpose,
            subject_id=trigger_id,
        )
        return {
            "trigger_id": trigger_id,
            "decision": decision.decision,
            "tier": decision.tier,
            "reason": decision.reason,
        }

    # ------------------------------------------------------------ rendering
    def render(
        self,
        *,
        semantic_content: str,
        emotion_label: str = "neutral",
        style: str = "default",
        response_id: str | None = None,
        acknowledgement: bool = False,
        variant: int = 0,
    ) -> dict[str, Any]:
        rid = response_id or self._next("resp")
        reservation = self.ctx.adapter.reserve(
            purpose="rendering",
            principal="cgk/agent",
            operation="render",
            estimate=BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
            max_tokens=64,
            idempotency_key=f"{rid}:render:reserve",
            session_id=self.ctx.session_id,
        )
        rendered = self.renderer.render(
            semantic_content=semantic_content,
            emotion_label=emotion_label,
            style=style,
            lease_id=reservation.public_id,
            response_id=rid,
            acknowledgement=acknowledgement,
            variant=variant,
        )
        self.ctx.adapter.settle(
            reservation,
            BudgetVector(compute_units=1, wall_ms=5, usd=0.001),
            idempotency_key=f"{rid}:render:settle",
            session_id=self.ctx.session_id,
        )
        if not rendered.boundary_check:
            self._emit(
                "boundary.violated",
                {
                    "rule_id": "rendering_boundary",
                    "severity": "high",
                    "detail_redacted": "renderer_boundary_blocked",
                    "action": "rejected",
                },
                purpose="rendering",
                subject_id=rid,
            )
        self._emit(
            "response.rendered",
            rendered.to_event_payload(),
            purpose="rendering",
            subject_id=rid,
        )
        return {
            "response_id": rid,
            "text": rendered.text,
            "boundary_check": rendered.boundary_check,
        }

    def _step_affect(self, appraisal: Any) -> Any:
        """Advance the AI's own affect state one turn and emit `emotion.state`."""
        self._render_counter += 1
        state = self.affect.step(appraisal, response_id=f"{self.ctx.session_id}:turn-{self._render_counter}")
        self._emit(
            "emotion.state",
            {
                "valence": state.valence,
                "arousal": state.arousal,
                "dominance": state.dominance,
                "emotion_label": state.label,
                "intensity": state.intensity,
                "turn_index": state.turn_index,
                "appraisal_hash": sha256_hex(appraisal.to_dict()),
            },
            purpose="execution",
            subject_id=f"affect-{state.turn_index}",
        )
        return state

    def express(
        self,
        *,
        semantic_content: str,
        appraisal: Any | None = None,
        emotion_label: str | None = None,
        style: str = "short",
        response_id: str | None = None,
        persona_signals: list[dict[str, Any]] | None = None,
        max_sentences: int = 4,
    ) -> dict[str, Any]:
        """One-shot expression: optional appraisal -> affect step -> plan -> render.

        Local and deterministic; no LLM call and no token spend. The AI's own
        affect state carries over turns (inertia/decay/contagion), so the same
        appraisal does not always yield the same wording.
        """
        state = None
        if appraisal is not None:
            state = self._step_affect(appraisal)
            self.appraise_and_plan(
                intent="render", appraisal=appraisal, persona_signals=persona_signals, max_sentences=max_sentences
            )
        label = emotion_label or (state.label if state is not None else "neutral")
        acknowledgement = bool(state is not None and self.affect.acknowledgement_needed())
        rid = response_id or self._next("resp")
        variant = self._render_counter
        out = self.render(
            semantic_content=semantic_content,
            emotion_label=label if label in EMOTION_LABELS else _TONE_TO_LABEL.get(label, "neutral"),
            style=style,
            response_id=rid,
            acknowledgement=acknowledgement,
            variant=variant,
        )
        if state is not None:
            out["affect"] = state.to_dict()
        out["style_flags"] = [f.flag_type for f in self.auditor.audit(rid, out["text"])]
        return out

    def respond(
        self,
        *,
        semantic_content: str,
        intent: str = "reply",
        appraisal: Any | None = None,
        emotion_label: str | None = None,
        style: str = "normal",
        persona_signals: list[dict[str, Any]] | None = None,
        max_sentences: int = 4,
        response_id: str | None = None,
    ) -> dict[str, Any]:
        """Single chat entry point: optional appraisal -> affect -> plan -> render -> audit.

        Local and deterministic; no LLM call and no token spend. Affect persists
        across `respond()` calls on the same RelationLayer (inertia, decay, and
        seeded drift), so repeated turns vary instead of repeating one template.
        """
        plan = None
        state = None
        if appraisal is not None:
            state = self._step_affect(appraisal)
            plan = self.appraise_and_plan(
                intent=intent, appraisal=appraisal, persona_signals=persona_signals, max_sentences=max_sentences
            )
        label = emotion_label or (state.label if state is not None else "neutral")
        acknowledgement = bool(state is not None and self.affect.acknowledgement_needed())
        out = self.render(
            semantic_content=semantic_content,
            emotion_label=label if label in EMOTION_LABELS else _TONE_TO_LABEL.get(label, "neutral"),
            style=style,
            response_id=response_id,
            acknowledgement=acknowledgement,
            variant=self._render_counter,
        )
        out["style_flags"] = [f.flag_type for f in self.auditor.audit(out["response_id"], out["text"])]
        out["emotion_label"] = label
        out["plan"] = plan
        if state is not None:
            out["affect"] = state.to_dict()
        return out

    # ------------------------------------------------------------ style audit
    def audit_style(self, response_id: str, text: str) -> list[dict[str, Any]]:
        flags = self.auditor.audit(response_id, text)
        out: list[dict[str, Any]] = []
        for flag in flags:
            event_type = "sycophancy.flagged" if flag.flag_type == "sycophancy" else "performative_depth.flagged"
            self._emit(event_type, flag.to_event_payload(), purpose="execution", subject_id=response_id)
            out.append({"flag_type": flag.flag_type, "score": flag.score})
        return out

    # ------------------------------------------------------------ dependency
    def check_dependency_risk(
        self,
        *,
        pattern: str,
        severity: str,
        window: dict[str, Any],
        evidence_refs: list[str],
    ) -> None:
        self._emit(
            "dependency.risk.flagged",
            {
                "pattern": pattern,
                "severity": severity,
                "window": window,
                "evidence_refs": list(evidence_refs),
            },
            purpose="proactive",
        )

    def appraise_and_plan(
        self,
        *,
        intent: str,
        appraisal: Any,
        persona_signals: list[dict[str, Any]] | None = None,
        max_sentences: int = 4,
    ) -> dict[str, Any]:
        from .user_relation.emotion import DialoguePlanner, EmotionAppraiser

        result = EmotionAppraiser().appraise(appraisal)
        self._emit(
            "emotion.appraised",
            {
                "appraisal_hash": __import__("agh_cgk.adapters.agh_adapter", fromlist=["sha256_hex"]).sha256_hex(
                    appraisal.to_dict()
                ),
                "emotion_label": result.label,
                "intensity": result.intensity,
                "policy": result.policy.to_dict(),
            },
            purpose="execution",
        )
        plan = DialoguePlanner().plan(
            intent=intent, appraisal=appraisal, persona_signals=persona_signals, max_sentences=max_sentences
        )
        plan_id = self._next("dp")
        self._emit(
            "dialogue.planned",
            {
                "plan_id": plan_id,
                "intent": plan["intent"],
                "moves": plan["moves"],
                "emotion_label": plan.get("emotion", {}).get("label", "neutral"),
                "strategy": next((m.get("strategy") for m in plan["moves"] if m.get("strategy")), ""),
                "max_sentences": plan["max_sentences"],
            },
            purpose="execution",
            subject_id=plan_id,
        )
        plan["plan_id"] = plan_id
        return plan

    def privacy_should_audit(self, event_type: str) -> bool:
        return PrivacyPolicy(self.ctx.privacy.mode).should_audit(event_type)


def default_privacy() -> PrivacyPolicy:
    return PrivacyPolicy(AuditMode.BALANCED)
