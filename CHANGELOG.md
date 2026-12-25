# Changelog

All notable changes are documented here. Versions follow Semantic Versioning
(MAJOR.MINOR.PATCH) and each release has a matching git tag (`vX.Y.Z`).

## 0.3.0 (2026-12-25)

Research-driven iteration (see `docs/references.md`):

- P0: conformal predictive intervals in `BudgetEstimator` (`conformal_interval`, `conformal_estimate`)
  using the finite-sample quantile `ceil((n+1)(1-alpha))/n` (Angelopoulos & Bates 2023).
- P0: RFC 6962 transparent log (`federation/rfc6962.py`): domain-separated Merkle tree,
  audit/inclusion paths, consistency proofs, signed tree heads; verified against external CT rules.
- P0: indirect prompt-injection screen (`retrieval/injection.py`) on retrieved content in the learning loop;
  untrusted wrapping and explicit instruction hierarchy (OWASP LLM01 2025; Greshake et al. 2023;
  Instruction Hierarchy 2024; CaMeL/AgentDojo).
- P1: capability attenuation for UpdateLease (`leases/attenuate.py`, `UpdateLeaseManager.attenuate`):
  Biscuit/macaroon-style narrow-only delegation with verifiable parent digests.
- P1: Distinct-n metric in the diversity gate (Li et al. 2016); `distinct_n` reported in metrics.
- P1: signing-key rotation on `EventStore` (`rotate_signing_key`); old events stay verifiable while old keys remain.
- P1: `budget.calibration` recording can be driven by conformal estimates; estimator history is persistable.
- Tests: 229 green, zero real tokens; CI unchanged.

## 0.2.0 (2026-12-24)

- P0: real LLM adapters (`adapters/llm_real/`) with OpenAI-compatible and Anthropic messages backends, env-gated (`CGK_REAL_LLM=1`); real token usage recording.
- P0: history-based `BudgetEstimator` with confidence intervals, conservative reservations and `budget.calibration` events.
- P0: local corpus retrieval source and polluted-source stress dataset; duplicate/unlicensed evidence rejected.
- P0: real-run baseline script and reports (`docs/reports/`): 3 learning cycles + 3 relation cycles on a real LLM.
- P1: event write throughput benchmark; `EventStore.append_many`; `strict_sync` option.
- P1: diversity gate cache; async conditional promotion with recheck and automatic rollback.
- P1: distillation experiment (`scripts/distill_experiment.py`) and report.
- P2: framework-agnostic governed tool adapters (LangGraph/CrewAI/AutoGen shapes), `tool.called`/`tool.denied`/`framework.invoked` events.
- P2: audit bundle v2 (`agh-cgk-audit-bundle/2.0`) with JSON schema, redaction and external anchor prototype.
- P3: cost attribution, expression-quality trends, HTML audit report, `cgk-insights` CLI.
- P4 prototypes: formal verification gateway, Merkle federated audit, QQ bridge.
- Tests: 174 green, zero real tokens.

## 0.1.0 (2026-12-23)

- Initial release: governed cognitive kernel built on the AGH governance contract (`agh-governance-contract/1.0`).
- Event envelope, signing, idempotency, TTL, schema catalogue, L1 replay on AGH EventLog.
- Purpose-tagged ledger adapter with capped purpose budgets and no auto top-up.
- Question ledger, retrieval planning + budget pre-authorization, evidence signing, verified memory.
- Neuro-symbolic reasoning program with step checkpoints and T1/T2 deferral; AGH Arena arbitration.
- Skill graph, UpdateLease (scope/TTL/approver/max_change), diversity gate, version chain and rollback.
- Global causal ledger with aggregate violation detection and coordination tokens.
- User relation layer: Persona evidence graph, proactive outreach governance, emotion renderer,
  anti-sycophancy / performative-depth audits, privacy modes, QQ mock adapter.
- Optional governed distillation compiler (teacher pool -> student adapter).
- Tests: 129 green, zero real tokens.
