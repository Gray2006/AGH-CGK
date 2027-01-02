"""Optional unified host interface for next-generation cognition components.

No import-time or background model calls. Old RelationLayer/DSH entry points
remain unchanged. The host authenticates principal, chooses scope, supplies
resource bounds and observes actual outcomes independently.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from ..runtime.budget import BudgetLedger, _identifier
from ..runtime.capacity import Capacity, CapacityPool
from ..runtime.modules import ModuleKey, ModuleRegistry, ModuleSpec
from ..runtime.scheduler import Scheduler
from .affect_memory import AffectObservation, AffectTimeline, AffectTransition, response_guidance
from .dialogue import LexicalQuery, answer_lexical_query
from .experience import ExperienceArchive, Trial
from .lexicon import LexicalAlias, ScopedLexicon, Sense
from .planner import TaskPlanner
from .prediction import Forecast, PredictionArchive
from .recall import explicit_recall_query
from .world import Fact, WorldLedger


def _make_training(path, principal, scope):
    # Import the AGH-dependent skill/learning stack only on use.
    from .training_archive import TrainingArchive

    return TrainingArchive(path, principal, scope)


def __getattr__(name):
    # Preserve previously importable helper aliases, without eager loads for
    # callers that only create the kernel or access deterministic memory.
    if name == "decide":
        from .decision import decide

        return decide
    if name == "TrainingArchive":
        from .training_archive import TrainingArchive

        return TrainingArchive
    raise AttributeError(name)


_MODULES = {
    "lexicon": ScopedLexicon,
    "affect": AffectTimeline,
    "world": WorldLedger,
    "planner": TaskPlanner,
    "experience": ExperienceArchive,
}


class CognitiveKernel:
    """One authenticated principal and workspace, explicitly created by host.

    The protected data path is supplied by the host, not untrusted messages.
    Module demand estimates are host-owned reservations, not measured OS caps.
    """

    def __init__(
        self,
        path: Path,
        *,
        principal: str,
        scope: str,
        total_tokens: int,
        foreground_tokens: int,
        slots: int,
        capacity: Capacity,
        protected: Capacity,
        module_demands,
    ):
        _identifier(principal)
        _identifier(scope)
        names = set(module_demands)
        if names not in (set(_MODULES), set(_MODULES) | {"training"}) or any(
            type(v) is not Capacity for v in module_demands.values()
        ):
            raise ValueError("explicit module demand map required")
        self._path = Path(path)
        self.principal, self.scope = principal, scope
        # Validate owner before reading any existing cognitive or token ledger.
        with closing(sqlite3.connect(self._path, timeout=15)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            if "cognitive_host_identity" not in tables:
                if tables:
                    raise PermissionError("refusing to adopt an existing unbound database")
                db.execute("""CREATE TABLE cognitive_host_identity(
                    id INTEGER PRIMARY KEY CHECK(id=1),principal TEXT NOT NULL,scope TEXT NOT NULL)""")
                db.execute("INSERT INTO cognitive_host_identity VALUES(1,?,?)", (principal, scope))
            if db.execute("SELECT principal,scope FROM cognitive_host_identity WHERE id=1").fetchone() != (
                principal,
                scope,
            ):
                raise PermissionError("protected kernel database identity mismatch")
        self.budget = BudgetLedger(self._path, total=total_tokens, foreground=foreground_tokens, slots=slots)
        self.resources = CapacityPool(capacity, protected)
        self._registry = ModuleRegistry(self.resources)
        for name, cls in _MODULES.items():
            self._registry.register(
                ModuleSpec(
                    ModuleKey(name, "1"),
                    (),
                    module_demands[name],
                    lambda _, cls=cls: cls(self._path),
                    lambda _: None,
                )
            )
        if "training" in names:
            self._registry.register(
                ModuleSpec(
                    ModuleKey("training", "1"),
                    (),
                    module_demands["training"],
                    lambda _: _make_training(self._path, self.principal, self.scope),
                    lambda _: None,
                )
            )
        self.scheduler = Scheduler(self.budget, self.resources, self._registry)

    def _use(self, name):
        return self._registry.use(ModuleKey(name, "1"))

    def record_word(self, event: Sense, *, authorized: bool):
        if (
            authorized is not True
            or type(event) is not Sense
            or (event.scope, event.speaker) != (self.scope, self.principal)
        ):
            raise PermissionError("word not authorized for this identity")
        with self._use("lexicon") as lex:
            return lex.record(event, consent=True)

    def record_word_alias(self, event: LexicalAlias, *, authorized: bool):
        if (
            authorized is not True
            or type(event) is not LexicalAlias
            or (event.scope, event.speaker) != (self.scope, self.principal)
        ):
            raise PermissionError("alias not authorized for this identity")
        with self._use("lexicon") as lex:
            return lex.record_alias(event, consent=True)

    def word(self, term, contexts, *, effective_ms, known_ms, authorized: bool, aliases=False):
        if authorized is not True:
            raise PermissionError("explicit lookup authorization required")
        with self._use("lexicon") as lex:
            return answer_lexical_query(
                lex,
                LexicalQuery(self.scope, self.principal, term, contexts, effective_ms, known_ms),
                authorized=True,
                aliases=aliases,
            )

    def consider_definition(
        self, text, contexts, *, source, event_id, effective_ms, known_ms, source_kind, mode, authorized: bool
    ):
        if authorized is not True:
            raise PermissionError("explicit host learning permission required")
        from .definition_extract import explicit_definition_observation

        event = explicit_definition_observation(
            text,
            scope=self.scope,
            speaker=self.principal,
            contexts=contexts,
            source=source,
            event_id=event_id,
            effective_ms=effective_ms,
            known_ms=known_ms,
            source_kind=source_kind,
            mode=mode,
            authorized=True,
        )
        if event is None:
            return {"state": "not_applicable", "stored": False, "model_calls": 0}
        with self._use("lexicon") as lex:
            stored = lex.record(event, consent=True)
        return {"state": "unconfirmed_observation", "stored": stored, "term": event.term, "model_calls": 0}

    def retain_model_definition(self, proposal, examples, *, effective_ms, known_ms, authorized: bool):
        from .model_definition import ModelDefinitionArchive, ModelMeaning

        if (
            authorized is not True
            or type(proposal) is not ModelMeaning
            or (proposal.scope, proposal.speaker) != (self.scope, self.principal)
        ):
            raise PermissionError("model proposal identity mismatch")
        with self._use("lexicon") as lex:
            return ModelDefinitionArchive(lex).propose(
                proposal, examples, effective_ms=effective_ms, known_ms=known_ms, authorized=True
            )

    def model_definition(self, proposal_id, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit private review authorization required")
        from .model_definition import ModelDefinitionArchive

        with self._use("lexicon") as lex:
            return ModelDefinitionArchive(lex).get(self.scope, self.principal, proposal_id, authorized=True)

    def review_model_definition(self, proposal_id, *, accepted, receipt, independent, authorized: bool):
        if authorized is not True or independent is not True:
            raise PermissionError("explicit independent review authorization required")
        from .model_definition import ModelDefinitionArchive

        with self._use("lexicon") as lex:
            return ModelDefinitionArchive(lex).review(
                self.scope,
                self.principal,
                proposal_id,
                accepted=accepted,
                receipt=receipt,
                independent=True,
                authorized=True,
            )

    def propose_word(
        self, term, contexts, *, effective_ms, known_ms, minimum_sources=3, minimum_span_ms=86400000, authorized: bool
    ):
        if authorized is not True:
            raise PermissionError("explicit private candidate authorization required")
        with self._use("lexicon") as lex:
            return lex.propose(
                self.scope,
                self.principal,
                term,
                contexts,
                effective_ms=effective_ms,
                known_ms=known_ms,
                minimum_sources=minimum_sources,
                minimum_span_ms=minimum_span_ms,
                authorized=True,
            )

    def recall_text(self, text, term_contexts, *, effective_ms, known_ms, authorized: bool):
        """Explicit host entry point: narrow verified recall, otherwise no routing."""
        query = explicit_recall_query(
            text,
            term_contexts,
            scope=self.scope,
            speaker=self.principal,
            effective_ms=effective_ms,
            known_ms=known_ms,
            authorized=authorized,
        )
        if query is None:
            return None
        with self._use("lexicon") as lex:
            return answer_lexical_query(lex, query, authorized=True)

    def record_affect(self, event: AffectObservation, *, authorized: bool):
        if (
            authorized is not True
            or type(event) is not AffectObservation
            or event.scope != self.scope
            or event.role != "person"
            or event.subject != self.principal
        ):
            raise PermissionError("person emotion identity mismatch")
        with self._use("affect") as affect:
            return affect.record(event, consent=True)

    def record_affect_transition(self, transition: AffectTransition, *, authorized: bool):
        if (
            authorized is not True
            or type(transition) is not AffectTransition
            or (transition.observation.scope, transition.observation.subject) != (self.scope, self.principal)
        ):
            raise PermissionError("direct person report identity mismatch")
        with self._use("affect") as affect:
            return affect.record_transition(transition, consent=True)

    def contextual_guidance(
        self, context, episode, *, effective_ms, known_ms, max_age_ms, humor_opt_in, no_humor, authorized: bool
    ):
        if authorized is not True:
            raise PermissionError("explicit scoped episode authorization required")
        with self._use("affect") as affect:
            state = affect.current_transition(
                self.scope,
                self.principal,
                context,
                episode,
                effective_ms=effective_ms,
                known_ms=known_ms,
                max_age_ms=max_age_ms,
            )
        return {
            **response_guidance(state, speaker=self.principal, humor_opt_in=humor_opt_in, no_humor=no_humor),
            "state": state["state"],
            "evidence": state["evidence"],
            "model_calls": 0,
        }

    def guidance(self, *, effective_ms, known_ms, max_age_ms, humor_opt_in, no_humor, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("affect") as affect:
            state = affect.current(
                self.scope,
                self.principal,
                "person",
                effective_ms=effective_ms,
                known_ms=known_ms,
                max_age_ms=max_age_ms,
            )
            return response_guidance(state, speaker=self.principal, humor_opt_in=humor_opt_in, no_humor=no_humor)

    def observe_fact(self, event: Fact, *, authorized: bool):
        if authorized is not True or type(event) is not Fact or event.scope != self.scope:
            raise PermissionError("fact identity mismatch")
        with self._use("world") as world:
            return world.record(event, authorized=True)

    def resolve(self, subject, relation, context, *, effective_ms, known_ms, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("world") as world:
            return world.resolve(self.scope, subject, relation, context, effective_ms=effective_ms, known_ms=known_ms)

    def resolve_indexed(self, slots, *, effective_ms, known_ms, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("world") as world:
            return world.resolve_indexed_many(self.scope, slots, effective_ms=effective_ms, known_ms=known_ms)

    def recommend(self, perspectives, *, effective_ms, known_ms, authorized: bool, indexed=False):
        if authorized is not True:
            raise PermissionError("authorization required")
        from .decision import decide

        with self._use("world") as world:
            return decide(
                world,
                self.scope,
                perspectives,
                effective_ms=effective_ms,
                known_ms=known_ms,
                authorized=True,
                indexed=indexed,
            )

    def forecast(self, event: Forecast, *, authorized: bool):
        if authorized is not True or type(event) is not Forecast or event.scope != self.scope:
            raise PermissionError("prediction scope mismatch")
        with self._use("world") as world:
            return PredictionArchive(self._path, world).register(event, authorized=True)

    def evaluate_prediction(self, case_id, *, known_ms, receipt, independently_verified, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("world") as world:
            return PredictionArchive(self._path, world).evaluate(
                self.scope,
                case_id,
                known_ms=known_ms,
                receipt=receipt,
                independently_verified=independently_verified,
                authorized=True,
            )

    def plan(self, plan, steps, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("planner") as planner:
            return planner.create(plan, self.scope, steps, authorized=True)

    def task_status(self, plan, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("planner") as planner:
            return planner.status(plan, self.scope)

    def dispatch(self, plan, step, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit per-step authorization required")
        with self._use("planner") as planner:
            return planner.dispatch(plan, self.scope, step, authorized=True)

    def bind_step_evidence(self, plan, step, claims, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit guard binding required")
        with self._use("planner") as planner:
            return planner.bind_guard(plan, self.scope, step, claims, authorized=True)

    def dispatch_with_evidence(self, plan, step, *, effective_ms, known_ms, authorized: bool, indexed=False):
        if authorized is not True:
            raise PermissionError("explicit per-step authorization required")
        with self._use("world") as world, self._use("planner") as planner:
            return planner.dispatch_guarded(
                world,
                plan,
                self.scope,
                step,
                effective_ms=effective_ms,
                known_ms=known_ms,
                authorized=True,
                indexed=indexed,
            )

    def settle_step(self, plan, step, *, success, receipt, verified, authorized):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("planner") as planner:
            return planner.settle(plan, self.scope, step, success=success, receipt=receipt, verified=verified)

    def settle_step_with_trial(self, plan, step, trial: Trial, *, success: bool, verified: bool, authorized: bool):
        if authorized is not True or verified is not True:
            raise PermissionError("explicit verified outcome and learning authorization required")
        with self._use("planner") as planner, self._use("experience") as archive:
            return planner.settle_with_trial(
                archive, plan, self.scope, step, trial, success=success, verified=verified, authorized=True
            )

    def record_trial(self, trial: Trial, *, independently_verified: bool, authorized: bool):
        if authorized is not True or type(trial) is not Trial or trial.scope != self.scope:
            raise PermissionError("trial scope mismatch")
        with self._use("experience") as archive:
            return archive.record(trial, independently_verified=independently_verified, authorized=True)

    def capability(self, family, strategy, version, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("experience") as archive:
            return archive.capability(self.scope, family, strategy, version)

    def withdraw_word_source(self, source, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("lexicon") as lex:
            return lex.withdraw(self.scope, self.principal, source, consent=True)

    def withdraw_affect_source(self, source, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("affect") as affect:
            return affect.withdraw(self.scope, self.principal, "person", source, consent=True)

    def withdraw_fact_source(self, source, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("world") as world:
            return world.withdraw(self.scope, source, authorized=True)

    def mark_step_unknown(self, plan, step, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("planner") as planner:
            return planner.mark_unknown(plan, self.scope, step, authorized=True)

    def recover_interrupted_steps(self, plan, steps, *, worker_stopped: bool, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit recovery authorization required")
        with self._use("planner") as planner:
            return planner.recover_interrupted(plan, self.scope, steps, worker_stopped=worker_stopped, authorized=True)

    def invalidate_step(self, plan, step, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("authorization required")
        with self._use("planner") as planner:
            return planner.invalidate(plan, self.scope, step, authorized=True)

    def retain_training(self, rows, *, independently_verified: bool, authorized: bool):
        if authorized is not True or independently_verified is not True:
            raise PermissionError("explicit verified training authorization required")
        with self._use("training") as archive:
            return archive.record(rows, independently_verified=True, authorized=True)

    def fit_training(
        self,
        *,
        allowed_attributes,
        guard_attributes=(),
        minimum_support=4,
        minimum_domains=2,
        max_conditions=1,
        authorized: bool,
    ):
        if authorized is not True:
            raise PermissionError("explicit training authorization required")
        with self._use("training") as archive:
            return archive.fit(
                allowed_attributes=allowed_attributes,
                guard_attributes=guard_attributes,
                minimum_support=minimum_support,
                minimum_domains=minimum_domains,
                max_conditions=max_conditions,
                authorized=True,
            )

    def withdraw_training(self, receipt, *, authorized: bool):
        if authorized is not True:
            raise PermissionError("explicit withdrawal authorization required")
        with self._use("training") as archive:
            return archive.withdraw(receipt, authorized=True)

    def status(self):
        return {
            "modules": self._registry.status(),
            "resource_available": self.resources.available(),
            "budget": self.budget.snapshot(),
        }

    def trim(self):
        return self._registry.evict_idle()
