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
from .user_relation.curiosity import CuriosityExplorer, GapDetector, LearnedLexicon
from .user_relation.privacy import AuditMode, PrivacyPolicy
from .user_relation.proactive import ProactiveGovernor
from .user_relation.quality import DialogueQualityChecker
from .user_relation.renderer import EMOTION_LABELS, EmotionRenderer
from .user_relation.style import StyleAuditor
from .user_relation.voice import VoiceLearner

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
    voice: VoiceLearner = field(init=False)
    lexicon: LearnedLexicon = field(init=False)
    curiosity: CuriosityExplorer = field(init=False)
    quality: DialogueQualityChecker = field(init=False)
    _last_user_message: str = field(default="", init=False, repr=False)
    _last_emotion: dict[str, Any] = field(default_factory=dict, init=False, repr=False)
    _respond_counter: int = field(default=0, init=False, repr=False)
    _counter: int = field(default=0, init=False, repr=False)
    _render_counter: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self.persona = self.ctx.persona
        self.governor = ProactiveGovernor(self.ctx.governance)
        self.renderer = EmotionRenderer()
        self.auditor = StyleAuditor()
        self.affect = AffectDynamics()
        self.voice = VoiceLearner()
        self.lexicon = LearnedLexicon()
        self.curiosity = CuriosityExplorer(
            lexicon=self.lexicon,
            injection_guard=self.ctx.injection_guard if hasattr(self.ctx, "injection_guard") else None,
        )
        self.quality = DialogueQualityChecker()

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
        opening: str | None = None,
        closing: str = "",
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
            opening=opening,
            closing=closing,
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

    def _step_affect(self, appraisal: Any, *, user_valence: float | None = None) -> Any:
        """Advance the AI's own affect state one turn and emit `emotion.state`."""
        self._render_counter += 1
        state = self.affect.step(
            appraisal, user_valence=user_valence, response_id=f"{self.ctx.session_id}:turn-{self._render_counter}"
        )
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

    def _voice_parts(self, *, state: Any, semantic_content: str, style: str) -> tuple[str | None, str, str, bool]:
        """Pick learned opening/closing; acknowledgement only when it adds something."""
        self._respond_counter += 1
        turn = self._respond_counter
        cjk = any("\u4e00" <= ch <= "\u9fff" for ch in semantic_content)
        tone = self.affect.tone() if state is not None else "neutral"
        want_ack = bool(state is not None and self.affect.acknowledgement_needed())
        opening: str | None = None
        if want_ack and tone in ("concerned", "serious", "warm"):
            opening = self.voice.pick("acknowledge", cjk=cjk, turn=turn)
            # alternate the fixed pool with composition so the same situation never sounds canned
            if opening is not None and turn % 2 == 0:
                opening = self.voice.composition(
                    tone=tone, cjk=cjk, turn=turn, intensity=state.intensity if state is not None else 0.0
                )
        closing = self.voice.choose_closer(cjk=cjk, turn=turn) if style != "short" else ""
        if opening:
            self.voice.mark_used("", "acknowledge", "zh" if cjk else "en", opening, turn)
            self._mark_used_pending("acknowledge", opening, cjk, turn)
        if closing:
            self._mark_used_pending("close", closing, cjk, turn)
        return opening, closing, tone, want_ack

    def _mark_used_pending(self, function: str, phrase: str, cjk: bool, turn: int) -> None:
        self._pending_voice = [*getattr(self, "_pending_voice", []), (function, phrase, cjk, turn)]

    def _commit_voice_marks(self, response_id: str) -> None:
        pending = getattr(self, "_pending_voice", [])
        for function, phrase, cjk, turn in pending:
            self.voice.mark_used(response_id, function, "zh" if cjk else "en", phrase, turn)
        self._pending_voice = []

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
        affect state carries over turns (inertia/decay/contagion), and learned
        voice weights shape openings so wording varies and adapts to feedback.
        """
        state = None
        if appraisal is not None:
            state = self._step_affect(appraisal)
            self.appraise_and_plan(
                intent="render", appraisal=appraisal, persona_signals=persona_signals, max_sentences=max_sentences
            )
        label = emotion_label or (state.label if state is not None else "neutral")
        acknowledgement = bool(state is not None and self.affect.acknowledgement_needed())
        opening, closing, _tone, _want = self._voice_parts(state=state, semantic_content=semantic_content, style=style)
        rid = response_id or self._next("resp")
        out = self.render(
            semantic_content=semantic_content,
            emotion_label=label if label in EMOTION_LABELS else _TONE_TO_LABEL.get(label, "neutral"),
            style=style,
            response_id=rid,
            acknowledgement=acknowledgement,
            variant=self._render_counter,
            opening=opening,
            closing=closing,
        )
        self._commit_voice_marks(rid)
        if state is not None:
            out["affect"] = self.affect.to_dict()
        out["style_flags"] = [f.flag_type for f in self.auditor.audit(rid, out["text"])]
        out["emotion_label"] = label
        out["voice"] = {"opening": opening or "", "closing": closing}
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
        query: str | None = None,
        user_valence: float | None = None,
    ) -> dict[str, Any]:
        """Single chat entry point: optional appraisal -> affect -> plan -> render -> audit.

        Local and deterministic; no LLM call and no token spend. Affect persists
        across calls (inertia/decay/seeded drift); learned voice weights pick
        openings and closings. Call `feedback(response_id, signal)` after the user
        reacts to make future wording adapt.
        """
        plan = None
        state = None
        if appraisal is not None:
            state = self._step_affect(appraisal, user_valence=user_valence)
            plan = self.appraise_and_plan(
                intent=intent, appraisal=appraisal, persona_signals=persona_signals, max_sentences=max_sentences
            )
        label = emotion_label or (state.label if state is not None else "neutral")
        acknowledgement = bool(state is not None and self.affect.acknowledgement_needed())
        opening, closing, _tone, _want = self._voice_parts(state=state, semantic_content=semantic_content, style=style)
        out = self.render(
            semantic_content=semantic_content,
            emotion_label=label if label in EMOTION_LABELS else _TONE_TO_LABEL.get(label, "neutral"),
            style=style,
            response_id=response_id,
            acknowledgement=acknowledgement,
            variant=self._render_counter,
            opening=opening,
            closing=closing,
        )
        self._commit_voice_marks(out["response_id"])
        out["style_flags"] = [f.flag_type for f in self.auditor.audit(out["response_id"], out["text"])]
        out["emotion_label"] = label
        out["plan"] = plan
        out["voice"] = {"opening": opening or "", "closing": closing}
        if state is not None:
            out["affect"] = self.affect.to_dict()
        q = query if query is not None else self._last_user_message
        if q:
            report = self.quality.check(query=q, reply=out["text"])
            out["quality"] = report.to_dict()
            out["quality_warnings"] = list(report.warnings)
        return out

    def feedback(self, response_id: str, signal: str, *, note: str = "") -> dict[str, Any]:
        """Learn from the user's reaction to a response (accepted|liked|corrected|disliked|ignored)."""
        result = self.voice.feedback(response_id, signal, note=note)
        nudge_map = {
            "accepted": (0.06, 0.0, 0.02),
            "liked": (0.10, 0.05, 0.03),
            "corrected": (-0.06, 0.04, -0.03),
            "disliked": (-0.10, 0.06, -0.04),
            "ignored": (-0.02, 0.0, 0.0),
        }
        dv, da, dd = nudge_map.get(signal, (0.0, 0.0, 0.0))
        self.affect.nudge(valence=dv, arousal=da, dominance=dd, reason=signal)
        result["affect"] = self.affect.to_dict()
        self._emit(
            "dialogue.feedback",
            {"response_id": response_id, "signal": signal, "profile": result["profile"]},
            purpose="execution",
            subject_id=response_id,
        )
        self.voice_saved = getattr(self, "voice_saved", None)
        return result

    def curious_lookup(
        self,
        *,
        query: str = "",
        terms: list[str] | None = None,
        max_terms: int = 3,
    ) -> dict[str, Any]:
        """Detect unknown emotion words/concepts and learn them under governance.

        Uses the `exploration` purpose reservation when something is actually looked
        up, and emits `emotion.lexicon.learned` for admitted entries.
        """
        gaps = GapDetector().detect(query, self.lexicon, extra_terms=terms)[:max_terms]
        learned: list[dict[str, Any]] = []
        if not gaps:
            return {"gaps": [], "learned": learned, "skipped": True}
        reservation = self.ctx.adapter.reserve(
            purpose="exploration",
            principal="cgk/agent",
            operation="curious_lookup",
            estimate=BudgetVector(compute_units=float(len(gaps)), wall_ms=10, usd=0.001),
            max_tokens=16,
            idempotency_key=f"curious:{self._counter}:{gaps[0].term}",
            session_id=self.ctx.session_id,
        )
        for gap in gaps:
            result = self.curiosity.explore(gap)
            if not result["admitted"]:
                self._emit(
                    "emotion.lexicon.rejected",
                    {"term": gap.term, "reasons": list(result["rejected"])},
                    purpose="exploration",
                    subject_id=f"lex-{gap.term}",
                )
                continue
            entry = result["entry"]
            self._emit(
                "emotion.lexicon.learned",
                {
                    "term": entry["term"],
                    "definition_hash": sha256_hex(entry["definition"]),
                    "category": entry["category"],
                    "source_uri": entry["source_uri"],
                    "license": entry["license"],
                    "confidence": entry["confidence"],
                },
                purpose="exploration",
                subject_id=f"lex-{entry['term']}",
            )
            learned.append({"term": entry["term"], "definition": entry["definition"], "category": entry["category"]})
        self.ctx.adapter.settle(
            reservation,
            BudgetVector(compute_units=float(len(gaps)), wall_ms=10, usd=0.001),
            idempotency_key=f"curious:{self._counter}:settle",
            session_id=self.ctx.session_id,
        )
        return {"gaps": [g.term for g in gaps], "learned": learned, "skipped": False}

    def persist_state(self, path: str) -> dict[str, Any]:
        """Save learned voice, lexicon and affect state; never touches governance config."""
        import json
        from pathlib import Path

        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "voice": self.voice.export(),
            "lexicon": self.lexicon.to_dict(),
            "affect": self.affect.export_state(),
        }
        target.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return {"path": str(target), "voice_turns": self.voice.profile.turns, "lexicon": len(self.lexicon.entries)}

    def load_state(self, path: str) -> dict[str, Any]:
        import json
        from pathlib import Path

        target = Path(path)
        if not target.exists():
            return {"loaded": False, "path": str(target)}
        data = json.loads(target.read_text(encoding="utf-8"))
        if data.get("voice"):
            from .user_relation.voice import VoiceLearner, VoiceProfile

            learner = VoiceLearner(profile=VoiceProfile.from_dict((data["voice"] or {}).get("profile") or {}))
            learner._recent = list((data["voice"] or {}).get("recent") or [])
            self.voice = learner
        if data.get("lexicon"):
            from .user_relation.curiosity import LearnedLexicon

            self.lexicon = LearnedLexicon()
            for term, entry in ((data["lexicon"] or {}).get("entries") or {}).items():
                self.lexicon.entries[str(term).lower()] = entry
            self.curiosity = CuriosityExplorer(lexicon=self.lexicon, injection_guard=self.curiosity.injection_guard)
        if data.get("affect"):
            self.affect = AffectDynamics.from_state(data["affect"])
        return {"loaded": True, "path": str(target)}

    def reply_with_llm(
        self,
        *,
        user_message: str,
        appraisal: Any | None = None,
        style: str = "normal",
        intent: str = "reply",
        max_tokens: int = 256,
        response_id: str | None = None,
        user_valence: float | None = None,
    ) -> dict[str, Any]:
        """Chat turn with a real/mock LLM, still using CGK's appraisal, voice and audit.

        The LLM writes the semantic content under a system prompt that encodes the
        appraisal/affect state and the user's learned tone preferences; CGK then
        humanizes it and records events. Tokens are spent only by this explicit call
        (through `ctx.call_llm`, which reserves `execution` budget first).
        """
        if getattr(self.ctx, "llm", None) is None:
            raise RuntimeError("reply_with_llm requires ctx.llm (RealLLM or MockLLM)")
        state = self._step_affect(appraisal, user_valence=user_valence) if appraisal is not None else None
        plan = (
            self.appraise_and_plan(intent=intent, appraisal=appraisal, max_sentences=4)
            if appraisal is not None
            else None
        )
        tone = self.affect.tone()
        profile = self.voice.profile
        system = (
            "你是一个有自己情绪和判断的中文对话者。"
            f"当前内在状态：{self.affect.state.label}（valence={self.affect.state.valence:.2f}, "
            f"arousal={self.affect.state.arousal:.2f}, dominance={self.affect.state.dominance:.2f}）。"
            f"语气倾向：{tone}；偏好更直接：{profile.directness:.2f}；偏好更暖：{profile.warmth:.2f}；"
            f"偏好更简短：{1.0 - profile.verbosity:.2f}。"
            "只回应对方真正问的事，不做客套，不说'作为一个AI'，不列'首先其次'，"
            "不重复对方原话，不为了说话而说话；不确定就直说并给出验证方式。"
        )
        prompt = user_message if not plan else f"{user_message}\n（意图：{intent}）"
        llm_record = self.ctx.call_llm(
            prompt,
            max_tokens=max_tokens,
            operation="reply_llm",
            task_type="dialogue_reply",
            idempotency_key=f"reply:{response_id or self._counter}:llm",
            system=system,
        )
        text = str(llm_record.get("text") or "").strip()
        if not text:
            text = "（模型没有返回内容，我暂时说不上来。）"
        out = self.respond(
            semantic_content=text,
            intent=intent,
            appraisal=appraisal,
            emotion_label=state.label if state is not None else None,
            style=style,
            response_id=response_id,
            query=user_message,
            user_valence=user_valence,
        )
        out["llm_tokens"] = {"in": llm_record.get("tokens_in"), "out": llm_record.get("tokens_out")}
        out["system_prompt_hash"] = sha256_hex(system)
        return out

    def converse(
        self,
        *,
        user_message: str,
        reply_text: str | None = None,
        appraisal: Any | None = None,
        style: str = "normal",
        max_tokens: int = 256,
        learn_unknown: bool = True,
        response_id: str | None = None,
    ) -> dict[str, Any]:
        """One chat turn over a user message: infer appraisal, optionally look up unknowns, reply.

        - If `reply_text` is given, it is the semantic content (local, no LLM).
        - Otherwise `ctx.llm` must be configured; the model writes under CGK's system prompt.
        - Unknown emotion terms in the message are looked up under `exploration` budget.
        """
        from .user_relation.emotion import infer_appraisal, infer_user_valence

        self._last_user_message = user_message
        adopted = self.voice.learn_from_dialogue(user_message, tone=self.affect.tone())
        learned: list[dict[str, Any]] = []
        if learn_unknown:
            try:
                lookup = self.curious_lookup(query=user_message, max_terms=2)
                learned = lookup.get("learned", [])
            except Exception:
                learned = []
        resolved_appraisal = appraisal if appraisal is not None else infer_appraisal(user_message)
        inferred_valence = infer_user_valence(user_message)
        if reply_text is None:
            out = self.reply_with_llm(
                user_message=user_message,
                appraisal=resolved_appraisal,
                style=style,
                max_tokens=max_tokens,
                response_id=response_id,
                user_valence=inferred_valence if inferred_valence else None,
            )
        else:
            out = self.respond(
                semantic_content=reply_text,
                intent="reply",
                appraisal=resolved_appraisal,
                style=style,
                response_id=response_id,
                user_valence=inferred_valence if inferred_valence else None,
            )
        out["inferred_appraisal"] = resolved_appraisal.to_dict()
        out["learned_terms"] = learned
        out["adopted_phrases"] = adopted
        if "quality" not in out:
            report = self.quality.check(query=user_message, reply=out["text"])
            out["quality"] = report.to_dict()
            out["quality_warnings"] = list(report.warnings)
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
