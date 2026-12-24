# Changelog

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
- Audit bridge mirroring cognitive events into AGH AuditSession (verify/replay/redacted export).
- Tests: unit, contract, replay, tamper, budget, governance, e2e_mock; zero real token usage.