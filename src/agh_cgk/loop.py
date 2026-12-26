"""The autonomous self-directed learning loop, wired as deterministic mock steps.

Observation -> question -> exploration budget -> search -> evidence -> memory ->
hypothesis -> reasoning -> arena -> skill candidate -> replay/contract/diversity ->
T0/T1/T2 gate -> UpdateLease -> promote -> monitor/flag -> new question.

Every external action is preceded by a purpose-tagged reservation and produces an
signed event. Nothing here calls a real model or network.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from inspect import Parameter, signature
from typing import Any

from .adapters.agh_adapter import BudgetVector
from .adapters.agh_adapter import KeyRing as AGHKeyRing
from .adapters.retrieval import MockRetriever, Retriever
from .events.clock import Clock, SystemClock
from .events.models import CognitiveEvent
from .events.signing import EventKeyRing
from .events.store import EventStore, make_event
from .governance.arena_adapter import ArenaArbiter
from .governance.gate import GovernanceGate
from .leases.lease import UpdateLeaseManager
from .ledger_adapter import LedgerAdapter
from .memory import PersonaGraph, VerifiedMemory
from .questions import QuestionLedger
from .reasoning import Hypothesis, ReasoningDeferred, ReasoningProgram, ReasoningRun, builtin_primitives
from .retrieval import EvidenceLedger, EvidenceSigner, RetrievalPlanner
from .skills import SkillGraph
from .user_relation.privacy import AuditMode, PrivacyPolicy


@dataclass
class CGKContext:
    """Shared wiring for the loop and relation layer."""

    session_id: str = "sess-1"
    task_id: str = "task-1"
    agent_id: str = "cgk-agent"
    clock: Clock = field(default_factory=SystemClock)
    ring: EventKeyRing = field(default_factory=lambda: EventKeyRing({"cgk": b"cgk-event-secret"}))
    kid: str = "cgk"
    budget: BudgetVector = field(default_factory=lambda: BudgetVector(compute_units=1000, wall_ms=60000, usd=10.0))
    store: EventStore = field(init=False)
    adapter: LedgerAdapter = field(init=False)
    questions: QuestionLedger = field(init=False)
    evidence_signer: EvidenceSigner = field(init=False)
    evidence: EvidenceLedger = field(init=False)
    memory: VerifiedMemory = field(init=False)
    persona: PersonaGraph = field(init=False)
    governance: GovernanceGate = field(init=False)
    leases: UpdateLeaseManager = field(init=False)
    skills: SkillGraph = field(init=False)
    planner: RetrievalPlanner = field(init=False)
    reasoning: ReasoningProgram = field(init=False)
    arena: ArenaArbiter = field(init=False)
    privacy: PrivacyPolicy = field(default_factory=lambda: PrivacyPolicy(AuditMode.BALANCED))
    policy: dict[str, Any] = field(default_factory=dict)
    estimator: Any = None
    injection_guard: Any = None
    llm: Any = None
    llm_purpose: str = "execution"

    def __post_init__(self) -> None:
        from .adapters.agh_adapter import Ledger

        self.store = EventStore(None, self.ring, self.kid, clock=self.clock)
        self.adapter = LedgerAdapter(Ledger(self.budget, clock=self.clock.now_ms), clock=self.clock)
        self.questions = QuestionLedger(clock=self.clock)
        agh_ring = AGHKeyRing.with_secret("retrieval", b"retrieval-secret")
        self.evidence_signer = EvidenceSigner(agh_ring, "retrieval")
        self.evidence = EvidenceLedger(self.evidence_signer)
        self.memory = VerifiedMemory(self.ring)
        self.persona = PersonaGraph(self.ring)
        self.governance = GovernanceGate()
        self.leases = UpdateLeaseManager(self.clock)
        self.skills = SkillGraph(self.governance, self.leases)
        self.planner = RetrievalPlanner()
        self.reasoning = ReasoningProgram(builtin_primitives())
        self.arena = ArenaArbiter()
        if self.estimator is None:
            from .ledger_adapter.estimator import BudgetEstimator

            self.estimator = BudgetEstimator()
        if self.injection_guard is None:
            from .retrieval.injection import InjectionGuard

            self.injection_guard = InjectionGuard()

    def call_llm(
        self,
        prompt: str,
        *,
        max_tokens: int = 128,
        operation: str = "llm",
        task_type: str = "default",
        idempotency_key: str,
        system: str | None = None,
    ) -> dict[str, Any]:
        """Call the configured LLM under a pre-authorised reservation.

        Returns {"text", "tokens_in", "tokens_out", "estimated_tokens"}. Works
        with MockLLM (tokens estimated locally) and RealLLM (real usage).
        """
        if self.llm is None:
            raise RuntimeError("no llm configured on CGKContext")
        model = getattr(getattr(self.llm, "config", None), "model", type(self.llm).__name__)
        estimate = self.estimator.estimate(purpose=self.llm_purpose, model=model, task_type=task_type)
        estimate_tokens = max(1, estimate.total_tokens)
        price = 0.0
        # History, references and revision drafts can grow much faster than a
        # per-task moving estimate. Account for this request before reserving.
        if task_type in ("dialogue_reply", "dialogue_revision"):
            if hasattr(self.llm, "last_usage"):
                price = getattr(getattr(self.llm, "config", None), "usd_per_1k_tokens", 0.0) / 1000
                # Conservative byte bound for the two text messages and framing.
                input_bound = len((prompt + (system or "")).encode("utf-8")) + 32
                estimate_tokens = max(estimate_tokens, input_bound + max_tokens)
            else:
                # Same local accounting convention as the mock settlement below.
                estimate_tokens = max(estimate_tokens, max(1, len(prompt) // 4) + max(16, estimate.tokens_out))
        reservation = self.adapter.reserve(
            purpose=self.llm_purpose,
            principal="cgk/agent",
            operation=operation,
            estimate=BudgetVector(compute_units=float(estimate_tokens), wall_ms=2000, usd=price * estimate_tokens),
            max_tokens=max_tokens,
            idempotency_key=f"{idempotency_key}:reserve",
            session_id=self.session_id,
        )
        try:
            # Detect legacy signatures before dispatch. A provider may raise TypeError
            # after sending a billable request; never retry that request implicitly.
            complete = self.llm.complete
            try:
                params = signature(complete).parameters
            except (TypeError, ValueError):
                params = None
            accepts_system = (
                params is None
                or "system" in params
                or any(param.kind == Parameter.VAR_KEYWORD for param in params.values())
            )
            if accepts_system:
                text = complete(prompt, max_tokens=max_tokens, system=system)
            else:
                text = complete(prompt, max_tokens=max_tokens)
        except Exception:
            self.adapter.release(reservation)
            raise
        usage = getattr(self.llm, "last_usage", lambda: None)()
        if usage is not None and getattr(usage, "ok", False):
            tokens_in, tokens_out = int(usage.tokens_in), int(usage.tokens_out)
        else:
            tokens_in, tokens_out = max(1, len(prompt) // 4), max(1, len(text) // 4)
        actual_tokens = tokens_in + tokens_out
        self.adapter.settle(
            reservation,
            BudgetVector(compute_units=float(max(1, actual_tokens)), wall_ms=20, usd=price * actual_tokens),
            idempotency_key=f"{idempotency_key}:settle",
            session_id=self.session_id,
        )
        self.estimator.record_usage(
            purpose=self.llm_purpose, model=model, task_type=task_type, tokens_in=tokens_in, tokens_out=tokens_out
        )
        record = self.estimator.calibrate(
            purpose=self.llm_purpose,
            model=model,
            task_type=task_type,
            estimated_tokens=estimate_tokens,
            actual_tokens=actual_tokens,
        )
        self.emit(
            "budget.calibration",
            record.to_event_payload(lease_id=reservation.public_id),
            purpose=self.llm_purpose,
            idempotency_key=f"budget.calibration:{idempotency_key}",
        )
        return {"text": text, "tokens_in": tokens_in, "tokens_out": tokens_out, "estimated_tokens": estimate_tokens}

    def emit(
        self,
        event_type: str,
        payload: dict[str, Any],
        *,
        purpose: str = "execution",
        idempotency_key: str | None = None,
        parent_event_id: str | None = None,
    ) -> CognitiveEvent:
        event = make_event(
            event_type=event_type,
            session_id=self.session_id,
            task_id=self.task_id,
            agent_id=self.agent_id,
            purpose=purpose,
            payload=payload,
            idempotency_key=idempotency_key or f"{event_type}:{payload.get('question_id', '')}",
            parent_event_id=parent_event_id,
            created_at=self.clock.now_iso(),
        )
        return self.store.append(event)


@dataclass
class LearningLoop:
    ctx: CGKContext
    retriever: Retriever = field(default_factory=MockRetriever)
    id_prefix: str = ""
    _counter: int = field(default=0, init=False, repr=False)
    _last_event: CognitiveEvent | None = field(default=None, init=False, repr=False)

    @staticmethod
    def _sha(value: Any) -> str:
        from .adapters.agh_adapter import sha256_hex

        return sha256_hex(value)

    def _next(self, prefix: str) -> str:
        self._counter += 1
        return f"{self.id_prefix}{prefix}-{self._counter:03d}"

    def _emit(self, event_type: str, payload: dict[str, Any], **kwargs: Any) -> CognitiveEvent:
        key = (
            kwargs.pop("idempotency_key", None)
            or f"{event_type}:{payload.get('question_id', '')}:{self.id_prefix}{self._counter}"
        )
        if self._last_event is not None and kwargs.get("parent_event_id") is None:
            kwargs["parent_event_id"] = self._last_event.event_id
        event = self.ctx.emit(event_type, payload, idempotency_key=key, **kwargs)
        if event.event_type != "degraded.unknown":
            self._last_event = event
        return event

    # -------------------------------------------------------------- step 1
    def create_question(
        self,
        *,
        trigger: str,
        question: str,
        expected_info_gain: float,
        exploration_budget: BudgetVector,
    ) -> str:
        qid = self._next("q")
        self.ctx.questions.create(
            question_id=qid,
            trigger=trigger,
            question=question,
            expected_info_gain=expected_info_gain,
            exploration_budget=exploration_budget,
        )
        self._emit(
            "question.created",
            {
                "question_id": qid,
                "trigger": trigger,
                "question": question,
                "expected_info_gain": expected_info_gain,
                "exploration_budget": exploration_budget.model_dump(),
            },
            purpose="exploration",
        )
        return qid

    # -------------------------------------------------------------- step 2
    def search_and_ingest(
        self,
        *,
        question_id: str,
        query: str,
        max_tokens: int = 64,
        max_usd: float = 0.02,
        expected_gain: float = 0.5,
        sources: list[str] | None = None,
        wall_limit_ms: int | None = None,
    ) -> dict[str, Any]:
        q = self.ctx.questions.get(question_id)
        search_id = self._next("s")
        plan = self.ctx.planner.plan(
            search_id=search_id,
            question_id=question_id,
            query=query,
            max_tokens=max_tokens,
            max_usd=max_usd,
            expected_gain=expected_gain,
            sources=sources,
        )
        if wall_limit_ms is not None:
            from dataclasses import replace

            plan = replace(
                plan,
                estimate=BudgetVector(
                    compute_units=plan.estimate.compute_units,
                    wall_ms=max(plan.estimate.wall_ms, wall_limit_ms),
                    usd=plan.estimate.usd,
                ),
            )
        estimate = plan.estimate
        if not estimate.le(q.remaining_exploration()):
            self._emit(
                "budget.exceeded",
                {
                    "purpose": "exploration",
                    "lease_id": "",
                    "requested": estimate.model_dump(),
                    "available": q.remaining_exploration().model_dump(),
                    "violation": "cap",
                    "action": "halted",
                },
                purpose="exploration",
            )
            return {"ok": False, "reason": "question_exploration_budget_exceeded", "search_id": search_id}
        try:
            reservation = self.ctx.adapter.reserve(
                purpose="exploration",
                principal="cgk/agent",
                operation="search",
                estimate=estimate,
                max_tokens=max_tokens,
                idempotency_key=f"{search_id}:reserve",
                session_id=self.ctx.session_id,
            )
        except Exception as exc:
            available = getattr(exc, "available", None)
            self._emit(
                "budget.exceeded",
                {
                    "purpose": "exploration",
                    "lease_id": "",
                    "requested": estimate.model_dump(),
                    "available": available.model_dump() if available is not None else {},
                    "violation": "cap",
                    "action": "halted",
                },
                purpose="exploration",
            )
            return {"ok": False, "reason": f"reservation_denied:{exc}", "search_id": search_id}
        self.ctx.questions.start_search(question_id, search_id)
        self._emit(
            "search.reserved",
            {
                "search_id": search_id,
                "question_id": question_id,
                "plan_hash": plan.plan_hash(),
                "lease_id": reservation.public_id,
                "estimate": estimate.model_dump(),
                "max_tokens": max_tokens,
                "queries": list(plan.queries),
                "sources": list(plan.sources),
            },
            purpose="exploration",
        )
        started = self.ctx.clock.now_ms() if wall_limit_ms is not None else 0
        try:
            results = self.retriever.search(query, sources=plan.sources, max_tokens=max_tokens)
        except Exception:
            self.ctx.adapter.release(reservation)
            self._emit(
                "search.completed",
                {
                    "search_id": search_id,
                    "question_id": question_id,
                    "lease_id": reservation.public_id,
                    "actual": BudgetVector().model_dump(),
                    "results_count": 0,
                    "evidence_refs": [],
                    "rejected_count": 0,
                },
                purpose="exploration",
            )
            return {"ok": False, "reason": "retrieval_failed", "search_id": search_id}
        elapsed = max(1, self.ctx.clock.now_ms() - started) if wall_limit_ms is not None else 10
        timed_out = wall_limit_ms is not None and elapsed > estimate.wall_ms
        if timed_out:
            self._emit(
                "budget.exceeded",
                {
                    "purpose": "exploration",
                    "lease_id": reservation.public_id,
                    "requested": {"wall_ms": elapsed},
                    "available": estimate.model_dump(),
                    "violation": "over_reserved",
                    "action": "halted",
                },
                purpose="exploration",
            )
            results = []
        admitted: list[str] = []
        rejected = 0
        seen_content: set[str] = set()
        for i, item in enumerate(results):
            eid = f"{search_id}:ev-{i}"
            try:
                # Duplicate sources (same content/claim) are rejected even if the
                # first copy was itself rejected for licence/pollution.
                content_key = self._sha({"content": item.content, "claim": item.claim})
                if content_key in seen_content:
                    raise ValueError("duplicate_source")
                seen_content.add(content_key)
                if item.polluted or item.license == "unknown":
                    raise ValueError("polluted_or_unlicensed")
                # Indirect prompt-injection screen on untrusted retrieved text.
                decision = self.ctx.injection_guard.inspect(item.content)
                if self.ctx.injection_guard.inspect(item.claim).suspicious:
                    decision = self.ctx.injection_guard.inspect(item.claim)
                if decision.suspicious:
                    self._emit(
                        "prompt_injection.blocked",
                        {
                            "evidence_id": eid,
                            "question_id": question_id,
                            "signals": [s.signal_id for s in decision.signals],
                            "source_hash": self._sha({"content": item.content, "claim": item.claim}),
                        },
                        purpose="exploration",
                        idempotency_key=f"prompt_injection.blocked:{eid}",
                    )
                    raise ValueError("prompt_injection")
                ev = self.ctx.evidence.admit(
                    evidence_id=eid,
                    question_id=question_id,
                    source_uri=item.source_uri,
                    source_type=item.source_type,
                    content=item.content,
                    claim=item.claim,
                    counter_evidence=bool(item.claim.startswith("counter:")),
                    license=item.license,
                )
            except Exception:
                rejected += 1
                continue
            self.ctx.questions.add_evidence(question_id, eid)
            admitted.append(eid)
            self._emit(
                "evidence.signed",
                ev.to_event_payload(),
                purpose="exploration",
                idempotency_key=f"evidence.signed:{eid}",
            )
        actual = BudgetVector(compute_units=float(max(1, len(results))), wall_ms=elapsed, usd=min(max_usd, 0.001))
        self.ctx.adapter.settle(
            reservation, actual, idempotency_key=f"{search_id}:settle", session_id=self.ctx.session_id
        )
        # Report actual overrun to the global ledger; the per-question allowance
        # is exhausted on timeout and no late evidence may be admitted.
        self.ctx.questions.charge_exploration(question_id, estimate if timed_out else actual)
        self._emit(
            "search.completed",
            {
                "search_id": search_id,
                "question_id": question_id,
                "lease_id": reservation.public_id,
                "actual": actual.model_dump(),
                "results_count": len(results),
                "evidence_refs": admitted,
                "rejected_count": rejected,
            },
            purpose="exploration",
        )
        if timed_out:
            return {"ok": False, "reason": "lookup_timeout", "search_id": search_id}
        return {"ok": True, "search_id": search_id, "evidence": admitted, "rejected": rejected}

    # -------------------------------------------------------------- step 3
    def commit_memory(self, *, question_id: str, memory_id: str, content: str, evidence_refs: list[str]) -> str:
        reservation = self.ctx.adapter.reserve(
            purpose="execution",
            principal="cgk/agent",
            operation="memory_write",
            estimate=BudgetVector(compute_units=1, wall_ms=5, usd=0.0005),
            max_tokens=16,
            idempotency_key=f"{memory_id}:memory_write:reserve",
            session_id=self.ctx.session_id,
        )
        entry = self.ctx.memory.write(
            memory_id=memory_id,
            question_id=question_id,
            content=content,
            evidence_refs=evidence_refs,
            kid=self.ctx.kid,
            evidence_verifier=self.ctx.evidence,
        )
        self._emit(
            "memory.written",
            {
                "memory_id": memory_id,
                "question_id": question_id,
                "content_hash": entry.content_hash,
                "evidence_refs": list(evidence_refs),
                "provenance": {
                    "signer": entry.provenance["signer"],
                    "signature": entry.provenance["signature"],
                    "evidence_refs": list(evidence_refs),
                },
            },
            purpose="execution",
        )
        self.ctx.adapter.settle(
            reservation,
            BudgetVector(compute_units=1, wall_ms=5, usd=0.0005),
            idempotency_key=f"{memory_id}:memory_write:settle",
            session_id=self.ctx.session_id,
        )
        return memory_id

    def retrieve_memory(self, *, memory_id: str, query: str = "") -> bool:
        import hashlib

        query_hash = hashlib.sha256(query.encode("utf-8")).hexdigest()
        try:
            entry = self.ctx.memory.retrieve_verified(memory_id, query=query)
        except Exception:
            self._emit(
                "memory.retrieved",
                {"memory_id": memory_id, "query_hash": query_hash, "verified": False, "evidence_refs": []},
                purpose="execution",
            )
            return False
        self._emit(
            "memory.retrieved",
            {
                "memory_id": memory_id,
                "query_hash": query_hash,
                "verified": True,
                "evidence_refs": list(entry.evidence_refs),
            },
            purpose="execution",
        )
        return True

    # -------------------------------------------------------------- step 4
    def propose_and_verify(
        self,
        *,
        question_id: str,
        statement: str,
        evidence_refs: list[str],
        features: list[str],
        claim: str,
        llm: bool = False,
    ) -> dict[str, Any]:
        hypothesis_id = self._next("h")
        h = Hypothesis(
            hypothesis_id=hypothesis_id,
            question_id=question_id,
            statement=statement,
            evidence_refs=list(evidence_refs),
            features=list(features),
            claim={"claim": claim},
        )
        self.ctx.questions.propose_hypothesis(question_id, hypothesis_id)
        self._emit("hypothesis.proposed", h.to_event_payload(), purpose="execution")
        # Pre-authorised reasoning run (one reservation covers the run).
        reservation = self.ctx.adapter.reserve(
            purpose="execution",
            principal="cgk/agent",
            operation="reason",
            estimate=BudgetVector(compute_units=5, wall_ms=20, usd=0.002),
            max_tokens=32,
            idempotency_key=f"{hypothesis_id}:reason:reserve",
            session_id=self.ctx.session_id,
        )
        run = ReasoningRun(run_id=self._next("run"), hypothesis_id=hypothesis_id)
        llm_record: dict[str, Any] | None = None
        if llm and self.ctx.llm is not None:
            prompt = (
                f"Question: {question_id}\nHypothesis: {statement}\nClaim: {claim}\n"
                "Return a short structured verdict line: SUPPORTED or REFUTED, followed by one reason."
            )
            previous_purpose = getattr(self.ctx, "llm_purpose", "execution")
            self.ctx.llm_purpose = "execution"
            try:
                llm_record = self.ctx.call_llm(
                    prompt,
                    max_tokens=256,
                    operation="reason_llm",
                    task_type="hypothesis_verdict",
                    idempotency_key=f"{hypothesis_id}:reason_llm",
                )
            except Exception:
                self.ctx.adapter.release(reservation)
                raise
            finally:
                self.ctx.llm_purpose = previous_purpose
        evidence_claims = [self.ctx.evidence.get(ref).claim_hash for ref in evidence_refs]
        verified_any = False
        try:
            record = self.ctx.reasoning.step(
                run,
                "check_claim",
                {"claim": claim, "evidence_claims": evidence_claims},
            )
            verified_any = bool(record.output.get("supported"))
        except ReasoningDeferred as deferred:
            self._emit(
                "reasoning.deferred",
                {
                    "run_id": run.run_id,
                    "hypothesis_id": hypothesis_id,
                    "step_index": deferred.step_index,
                    "reason": deferred.reason,
                    "target_tier": deferred.target_tier,
                },
                purpose="execution",
            )
        for record in run.steps:
            self._emit(
                "reasoning.step",
                {"run_id": run.run_id, "hypothesis_id": hypothesis_id, **record.to_event_payload()},
                purpose="execution",
            )
        if llm_record is not None:
            self._emit(
                "reasoning.step",
                {
                    "run_id": run.run_id,
                    "hypothesis_id": hypothesis_id,
                    "step_index": len(run.steps),
                    "primitive": "llm_verdict",
                    "inputs": {"claim": claim},
                    "output": {"verdict": llm_record["text"]},
                    "inputs_hash": self._sha({"claim": claim}),
                    "output_hash": self._sha(llm_record["text"]),
                    "checkpoint_hash": self._sha({"prev": run.last_checkpoint(), "llm": llm_record["text"]}),
                },
                purpose="execution",
                idempotency_key=f"reasoning.step:{hypothesis_id}:llm",
            )
        actual = BudgetVector(compute_units=1 + len(run.steps), wall_ms=5, usd=0.0005)
        self.ctx.adapter.settle(
            reservation, actual, idempotency_key=f"{hypothesis_id}:reason:settle", session_id=self.ctx.session_id
        )
        return {
            "hypothesis_id": hypothesis_id,
            "supported": verified_any,
            "run": run,
            "features": list(features),
            "llm_verdict": llm_record["text"] if llm_record else None,
        }

    # -------------------------------------------------------------- step 5
    def arbitrate(self, *, question_id: str, hypotheses: list[dict[str, Any]]) -> dict[str, Any]:
        result = self.ctx.arena.arbitrate_scored(hypotheses)
        self._emit(
            "hypothesis.arbitrated",
            {
                "question_id": question_id,
                "winner": result["winner"],
                "ranking": list(result["ranking"]),
                "contested": result["contested"],
                "dissents": list(result["dissents"]),
                "seed": result["seed"],
                "scores": {h["hypothesis_id"]: h["score"] for h in hypotheses},
            },
            purpose="execution",
        )
        return result

    # -------------------------------------------------------------- step 6
    def learn_skill(
        self,
        *,
        question_id: str,
        skill_id: str,
        version: str,
        artifact: str,
        scope: str = "skill",
        tier: str = "T1",
        approver: str = "system:cgk-verifier",
        human_approved: bool = False,
        user_facing: bool = False,
        replay_ok: bool | None = None,
        contract_ok: bool | None = None,
        diversity_required: bool = True,
    ) -> dict[str, Any]:
        update_reservation = self.ctx.adapter.reserve(
            purpose="update",
            principal="cgk/agent",
            operation="skill_update",
            estimate=BudgetVector(compute_units=2, wall_ms=10, usd=0.001),
            max_tokens=16,
            idempotency_key=f"{skill_id}:{version}:update:reserve",
            session_id=self.ctx.session_id,
        )
        try:
            candidate = self.ctx.skills.candidate(
                skill_id=skill_id,
                version=version,
                scope=scope,
                artifact=artifact,
                source_question_id=question_id,
                statement=artifact,
            )
        except Exception:
            self.ctx.adapter.release(update_reservation)
            raise
        self._emit("skill.candidate", candidate.to_event_payload(), purpose="update")
        try:
            verification = self.ctx.skills.verify(
                skill_id,
                version,
                replay_ok=replay_ok,
                contract_ok=contract_ok,
                diversity_required=diversity_required,
                candidate_text=artifact,
            )
        except Exception:
            self.ctx.adapter.release(update_reservation)
            raise
        self._emit(
            "skill.verified",
            {"skill_id": skill_id, "version": version, **verification},
            purpose="update",
        )
        if not verification["passed"]:
            self.ctx.adapter.settle(
                update_reservation,
                BudgetVector(compute_units=1, wall_ms=5, usd=0.0005),
                idempotency_key=f"{skill_id}:{version}:update:settle",
                session_id=self.ctx.session_id,
            )
            return {
                "promoted": False,
                "reason": "verification_failed",
                "checks": verification["checks"],
                "metrics": verification["metrics"],
            }
        lease_id = self._next("ul")
        previous = self.ctx.skills.get(skill_id).active_version or "none"
        try:
            lease = self.ctx.leases.request(
                lease_id=lease_id,
                agent_id=self.ctx.agent_id,
                scope=scope,
                candidate_ref=f"{skill_id}@{version}",
                max_change={"max_artifacts": 1, "max_diff_lines": 100},
                rollback_point=previous,
                approver=approver,
                tier=tier,
                ttl_ms=60_000,
                approved=True,
                proof_hash=None,
            )
        except Exception as exc:
            self._emit(
                "boundary.violated",
                {"rule_id": "update_lease", "severity": "high", "detail_redacted": str(exc), "action": "rejected"},
                purpose="update",
            )
            self.ctx.adapter.settle(
                update_reservation,
                BudgetVector(compute_units=1, wall_ms=5, usd=0.0005),
                idempotency_key=f"{skill_id}:{version}:update:settle",
                session_id=self.ctx.session_id,
            )
            return {"promoted": False, "reason": f"lease_denied:{exc}"}
        self._emit("update_lease.granted", lease.to_granted_payload(self.ctx.clock), purpose="update")
        try:
            promoted = self.ctx.skills.promote(
                skill_id,
                version,
                applicant=self.ctx.agent_id,
                lease_id=lease_id,
                tier=tier,
                checks=verification["checks"],
                approver=approver,
                human_approved=human_approved,
                user_facing=user_facing,
            )
        except Exception as exc:
            self.ctx.leases.settle(lease_id, "rejected")
            self._emit(
                "update_lease.settled",
                {"lease_id": lease_id, "outcome": "rejected", "change_hash": candidate.artifact_hash},
                purpose="update",
            )
            self._emit(
                "boundary.violated",
                {"rule_id": "skill_promotion", "severity": "high", "detail_redacted": str(exc), "action": "rejected"},
                purpose="update",
            )
            self.ctx.adapter.settle(
                update_reservation,
                BudgetVector(compute_units=1, wall_ms=5, usd=0.0005),
                idempotency_key=f"{skill_id}:{version}:update:settle",
                session_id=self.ctx.session_id,
            )
            return {"promoted": False, "reason": str(exc)}
        self._emit(
            "skill.promoted",
            {
                "skill_id": skill_id,
                "version": version,
                "lease_id": lease_id,
                "replay_head": self.ctx.store.head(),
                "rollback_point": promoted["rollback_point"],
                "tier": promoted["tier"],
            },
            purpose="update",
        )
        self._emit(
            "update_lease.settled",
            {"lease_id": lease_id, "outcome": "applied", "change_hash": candidate.artifact_hash},
            purpose="update",
        )
        self.ctx.adapter.settle(
            update_reservation,
            BudgetVector(compute_units=2, wall_ms=10, usd=0.001),
            idempotency_key=f"{skill_id}:{version}:update:settle",
            session_id=self.ctx.session_id,
        )
        return {
            "promoted": True,
            "version": version,
            "lease_id": lease_id,
            "rollback_point": promoted["rollback_point"],
        }

    def rollback_skill(self, skill_id: str, *, reason: str, to_version: str | None = None) -> dict[str, Any]:
        result = self.ctx.skills.rollback(skill_id, to_version=to_version, reason=reason)
        self._emit("skill.rolled_back", result, purpose="update")
        return result

    def flag_sample(self, *, question_id: str, reason: str, memory_id: str | None = None) -> str:
        """A failed sample opens a new question (curiosity loop closes)."""
        return self.create_question(
            trigger="flag",
            question=f"why did the sample fail: {reason}",
            expected_info_gain=0.6,
            exploration_budget=BudgetVector(compute_units=20, wall_ms=2000, usd=0.05),
        )

    def close_question(
        self, question_id: str, *, resolution: str, summary: str, evidence_refs: list[str] | None = None
    ) -> None:
        q = self.ctx.questions.get(question_id)
        refs = list(evidence_refs if evidence_refs is not None else q.evidence_refs)
        self.ctx.questions.close(question_id, resolution=resolution, summary=summary, evidence_refs=refs)
        self._emit(
            "question.closed",
            {"question_id": question_id, "resolution": resolution, "summary": summary, "evidence_refs": refs},
            purpose="exploration",
        )

    def run_mock_learning_cycle(self) -> dict[str, Any]:
        """Full local demo (mock retrieval): question -> ... -> skill promotion -> rollback -> flag."""
        result = self._run_sky_demo(budget_units=100, wall_ms=10_000, usd=0.2)
        if "skill_v1" in result:
            result["promoted"] = result.pop("skill_v1")
        return result

    def run_learning_cycle(
        self,
        *,
        question: str,
        query: str,
        claim: str | None = None,
        use_llm: bool = False,
        skill_id: str | None = None,
        artifact: str | None = None,
        version: str = "1.0.0",
        budget_units: float = 200.0,
        wall_ms: int = 20_000,
        usd: float = 0.5,
        sources: list[str] | None = None,
    ) -> dict[str, Any]:
        """Research a supplied question without inventing a claim or activating unchecked skills.

        A claim is source-backed only when admitted evidence contains that exact
        claim and (when opted in) the model does not veto it and returns SUPPORTED.
        This is not proof of truth. Skill promotion additionally requires actual
        replay and contract checkers registered by the integrating application.
        """
        qid = self.create_question(
            trigger="coverage_gap",
            question=question,
            expected_info_gain=0.8,
            exploration_budget=BudgetVector(compute_units=budget_units, wall_ms=wall_ms, usd=usd),
        )
        search = self.search_and_ingest(question_id=qid, query=query, max_tokens=16, max_usd=0.02, sources=sources)
        result = {"ok": False, "question_id": qid, "search": search}
        if not search["ok"] or not search.get("evidence") or not claim or not claim.strip():
            self.close_question(qid, resolution="abandoned", summary="Missing admitted evidence or explicit claim.")
            return {**result, "stage": "search_or_claim"}
        refs = [
            ref
            for ref in search["evidence"]
            if not self.ctx.evidence.get(ref).counter_evidence
            and self.ctx.evidence.get(ref).claim_hash == self._sha({"claim": claim})
        ]
        if not refs or any(self.ctx.evidence.get(ref).counter_evidence for ref in search["evidence"]):
            self.close_question(
                qid, resolution="abandoned", summary="Claim unsupported or conflicting evidence present."
            )
            return {**result, "stage": "verification"}
        hypothesis = self.propose_and_verify(
            question_id=qid,
            statement=claim,
            claim=claim,
            features=query.split(),
            evidence_refs=refs,
            llm=use_llm,
        )
        verdict = str(hypothesis.get("llm_verdict") or "").strip().split()
        if not hypothesis["supported"] or (use_llm and (not verdict or verdict[0].rstrip(":").upper() != "SUPPORTED")):
            self.close_question(qid, resolution="abandoned", summary="Verification did not support the claim.")
            return {**result, "stage": "verification", "llm_verdict": hypothesis.get("llm_verdict")}
        memory_id = self.commit_memory(question_id=qid, memory_id=self._next("m"), content=claim, evidence_refs=refs)
        skill = {"promoted": False, "reason": "no_verified_candidate"}
        if (
            skill_id
            and artifact
            and self.ctx.skills.replay_checker
            and self.ctx.skills.contract_checker
            and (skill_id not in self.ctx.skills._skills or version not in self.ctx.skills.get(skill_id).versions)
        ):
            skill = self.learn_skill(
                question_id=qid, skill_id=skill_id, version=version, artifact=artifact, replay_ok=None, contract_ok=None
            )
        self.close_question(qid, resolution="answered", summary="Source-backed claim recorded.", evidence_refs=refs)
        return {
            **result,
            "ok": True,
            "memory_id": memory_id,
            "memory_retrieved": self.retrieve_memory(memory_id=memory_id, query=query),
            "skill_v1": skill,
            "llm_verdict": hypothesis.get("llm_verdict"),
        }

    def _run_sky_demo(
        self,
        *,
        skill_id: str = "skill:explain-sky",
        base_version: str = "1.0.0",
        next_version: str = "1.1.0",
        budget_units: float = 200.0,
        wall_ms: int = 20_000,
        usd: float = 0.5,
    ) -> dict[str, Any]:
        """Deterministic synthetic-fixture demo, never used by generic learning."""
        question = "Why is the sky blue?"
        query = "sky blue Rayleigh scattering"
        if not isinstance(self.retriever, MockRetriever):
            raise TypeError("the sky demo requires MockRetriever")
        from .adapters.retrieval import RetrievalResult

        if isinstance(self.retriever, MockRetriever) and not any(
            r.source_uri == "mock://kb/1" for r in self.retriever.corpus
        ):
            self.retriever.add(
                RetrievalResult(
                    source_uri="mock://kb/1",
                    source_type="mock-web",
                    content="The sky is blue because of Rayleigh scattering in the atmosphere.",
                    claim="The sky is blue due to Rayleigh scattering",
                )
            )
        qid = self.create_question(
            trigger="coverage_gap",
            question=question,
            expected_info_gain=0.8,
            exploration_budget=BudgetVector(compute_units=budget_units, wall_ms=wall_ms, usd=usd),
        )
        search = self.search_and_ingest(question_id=qid, query=query, max_tokens=16, max_usd=0.02)
        if not search["ok"] or not search.get("evidence"):
            return {"ok": False, "stage": "search", "detail": search}
        h1 = self.propose_and_verify(
            question_id=qid,
            statement="Rayleigh scattering makes the sky blue.",
            evidence_refs=search["evidence"],
            features=["rayleigh", "blue", "scattering"],
            claim="The sky is blue due to Rayleigh scattering",
            llm=False,
        )
        h2 = self.propose_and_verify(
            question_id=qid,
            statement="Water reflection makes the sky blue.",
            evidence_refs=search["evidence"],
            features=["water", "reflection", "blue"],
            claim="Water reflection makes the sky blue",
            llm=False,
        )
        if not h1["supported"] or h2["supported"]:
            self.close_question(qid, resolution="abandoned", summary="Synthetic fixture verification failed.")
            return {"ok": False, "stage": "verification"}
        memory_id = self.commit_memory(
            question_id=qid,
            memory_id=self._next("m"),
            content="The sky is blue due to Rayleigh scattering.",
            evidence_refs=search["evidence"],
        )
        retrieved = self.retrieve_memory(memory_id=memory_id, query=query)
        arbitration = self.arbitrate(
            question_id=qid,
            hypotheses=[
                {
                    "hypothesis_id": h1["hypothesis_id"],
                    "statement": "Rayleigh",
                    "features": h1["features"],
                    "score": 0.8,
                },
                {"hypothesis_id": h2["hypothesis_id"], "statement": "Water", "features": h2["features"], "score": 0.3},
            ],
        )
        artifact_v1 = "Explain sky color via Rayleigh scattering with evidence-backed steps and varied phrasing."
        artifact_v2 = (
            "Describe Rayleigh scattering: shorter wavelengths scatter more, making the daytime sky look blue."
        )
        # This is deliberately a rollback demonstration, not a generic learner.
        if skill_id in self.ctx.skills._skills:
            existing = self.ctx.skills.get(skill_id).versions
            if base_version in existing or next_version in existing:
                base_version, next_version = f"{base_version}+{qid}", f"{next_version}+{qid}"
        skill1 = self.learn_skill(
            question_id=qid,
            skill_id=skill_id,
            version=base_version,
            artifact=artifact_v1,
            tier="T1",
            approver="system:cgk-verifier",
        )
        skill2 = self.learn_skill(
            question_id=qid,
            skill_id=skill_id,
            version=next_version,
            artifact=artifact_v2,
            tier="T1",
            approver="system:cgk-verifier",
        )
        rolled_back = None
        if skill1.get("promoted") and skill2.get("promoted"):
            rolled_back = self.rollback_skill(skill_id, reason="cycle rollback check", to_version=base_version)
        new_qid = self.flag_sample(question_id=qid, reason="cycle failure sample")
        self.close_question(qid, resolution="answered", summary="Rayleigh scattering confirmed by evidence.")
        return {
            "ok": True,
            "question_id": qid,
            "search": search,
            "memory_retrieved": retrieved,
            "hypotheses": [h1["hypothesis_id"], h2["hypothesis_id"]],
            "llm_verdicts": [h1.get("llm_verdict"), h2.get("llm_verdict")],
            "winner": arbitration["winner"],
            "skill_v1": skill1,
            "skill_v2": skill2,
            "rolled_back": rolled_back,
            "new_question_id": new_qid,
            "events": len(self.ctx.store.events),
        }
