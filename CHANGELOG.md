# Changelog

All notable changes are documented here. Version policy: X = major breakthrough,
Y = feature addition, Z = optimization and fixes. Published releases use immutable
git tags (vX.Y.Z); the source version and package metadata remain in sync.

## 2.0.0a1 (2027-01-02, independent preview)

- 独立实验性认知体系与资源调度中心：本地优先队列、预算和结算、模块按需加载、成本预测、异常恢复与共享证据索引。
- 情境情感记忆、词义及别名、受治理的研究候选、世界证据、AGH 协同和独立任务经验迭代接口。
- 保留原默认行为；未达实际自然表达、自主学习与长期负载要求的策略不自动启用。
- 预览使用独立环境和数据。不改变正式 v1.4.0 标签或稳定更新通道。
- 功能边界及实测说明见 [独立预览指南](docs/nextgen-preview.md)。

## 1.4.0 (2026-12-30)

- 实测 DSH 0.4.0-rc.2 和 0.2.1-rc.2 原生接入与确切宿主版本隔离。
- 私有 profile 首次使用手册、须知与后续差异通知，独立持久去重；受限环境诊断工具可关闭。
- 可选官方正式版本检查；经本人确认的独立 Git 增量源码准备，不安装、不切换原环境。
- 保留旧接口与状态；第三方 QQ 白名单不改变，未验证实际 QQ 路由与桌面弹窗。

## 1.3.0 (2026-12-30)

- Native DeepSeek Harness 0.2.1-rc.2 plugin, bounded local stdio bridge and real CGK `RelationLayer` review; no mock model or additional model requests.
- Opt-in completed-turn persistent learning, cross-session style context, event de-duplication, explicit review-tool switch and fail-closed handling of unavailable or cancelled calls.
- Actual official DSH registry and local Qwen generated-turn tests; 1,289 Python tests. Engineering integration is verified, not generalized answer quality. See [integration evidence](docs/dsh-integration.md).

## 1.2.0 (2026-12-29)

- Defer background learning imports and skip redundant feed parsing on idle polls. Preserve queue checks and acceptance rule validation.
- 1,286 offline regression tests.

- Add opt-in adaptive output ceilings, preserve historical trial identities and skip routine greeting retries.
- Reuse local encoder results by actual input and clear them on forgetting. Deduplicate background job submissions.
- Require verified evidence on demand and search extensions of independently reviewed pipelines.

## 1.1.0 (2026-12-29)

- Compact dialogue context and UTF-8 requests, filter history by time in SQLite and trim distribution metadata and unused artwork.
- 1,275 offline regression tests.

- Track time, evidence, conditions and knowledge gaps across project sources.
- Correct stale preferences and flag unsupported events and durations in drafts.
- Suspend recommendations on repeated failures and isolate fresh recovery cases.
- Add governed task verification and a three-domain transfer experiment.

## 1.0.0 (2026-12-28)

- Establish the public general task API with resumable factorial experiments, matched contrasts, repeated effects and rolling selection from paired policy costs.
- Exercise the BoardPhase parser on a separate local corpus, with discovery, held-out review and monitoring. No external data or parser is bundled.
- Add optional adaptive threshold transfer with a search-depth budget and paired synthetic benchmarks.

- Expand hierarchical goals and select integer probes from observed gaps, with optional cross-task boundary hints.

- Plan from operation dependencies, probe individual steps and retire regressing recommendations using fresh paired observations.

- Compose short pipelines from approved operations and prioritize counterexamples during offline discovery. Add inventory and telemetry examples.

- Suggest compatible strategies from independently reviewed goals in the same project. Reserve review sample IDs across the project and skip previously tried pairs in nominations.

- Add scoped task facts, failure review and skill aliases. Tighten source checks and dialogue safeguards.

## 0.17.0 (2026-12-28)

- Retain explicitly reported calm as a bounded emotional-memory state; do not refresh a historical cue when the user corrects their current feeling. Allow exact local emotional and outcome recalls without a configured model adapter.
- Route compound recall-and-action turns through normal generation with relevant prior memory, rather than swallowing the user's real task. Do not inject unrelated new-episode, hypothetical, quoted or explicitly unwanted memory.
- Reject as fact or proactive trigger a contradicted, assumed or historical event; retract explicitly invalidated outcomes from current and rollback memory without muting unrelated follow-ups.
- Protect durable communication preferences from reported or hypothetical instructions and honor the latest explicit change in humor preference.
- Serialize autonomous skill commit with persisted pause/reservation state, recheck the host's current privacy and evidence diversity policy, and prepare the audit outside the write locks.
- See [context and commit reliability report](docs/context-commit-reliability.md); no required dependency or additional routine LLM invocation.
- Improve event and preference semantics across conversations: local retraction, topic-level muting, correction of uncertain and quoted claims, and evidence-gated research retries. [Social learning](docs/social-learning.md) and [continuity trials](docs/continuity-trial.md).
- Add optional goal memory and local open-topic notes, including host-authorized everyday self-report capture, semantic retrieval with clarification for ambiguity, correction and forgetting. Local SQLite storage is plaintext; isolate and protect it per user. [Goal memory](docs/goal-trial.md), [open notes](docs/paired-notes.md), [everyday memory](docs/grounded-dialogue.md).
- Add opt-in grounded dialogue checks, bounded shared revision budget, repeated-phrase cleanup and multidimensional feedback-based strategy nomination. Independent two-round host review, no-regression checks and negative feedback/retraction can prevent or suspend adoption. Review remains experimental and is not automatically restored after restart.
- Include pinned local 14B, 16B, 30B and 35B-A3B model comparisons with raw records and failures. The 35B-A3B revised replay recalled 4/4 stored facts locally and reduced model calls from 13 to 9; the independent embedding test returned 4/8 directly, 3/8 for confirmation, and missed 1/8. Naturalness is not established: repairs can introduce fresh unsupported inferences. All new automatic capture and grounded dialogue features remain opt-in. [Full validation and limits](docs/grounded-dialogue.md).
- 1,184 offline regression tests and four cross-platform CI checks passed for the final functional candidate. This is a feature release, not the 1.0.0 milestone.

## 0.16.0 (2026-12-27)

- Track research goals across sessions, compare research strategies, and calibrate promotion forecasts against observed outcomes.
- Revisit struggling skills and retire recurring evidence warnings after verified recovery while retaining historical forecast errors.
- Track strategy feedback drift, preserve explicit voice preferences, and distinguish expected feelings from present emotions.
- Add synthetic timeline evaluation with local model servers and OpenAI, including offline replay and handling of exhausted API quota.

## 0.15.0 (2026-12-27)

- Add dynamic dialogue expression, contextual intent switching, and bounded generation controls with offline comparison and replay tools.
- Learn conversational cadence and explicit humor preferences. Opt-in longitudinal feedback temporarily avoids poorly rated strategies when a stronger alternative has enough evidence in the same scene.
- Prioritize public research that unlocks dependent topics, refine research questions after weak evidence, and detect disguised duplicate sources.
- Distinguish invitations to chat from requests for progress and prevent flagged replies from skewing longitudinal preference scores.

## 0.14.0 (2026-12-27)

- Add layered emotional continuity: recent 30-day summaries and bounded 180-day milestones from explicitly important or independently spaced self-reports. Older recall is clearly labelled, reads never refresh retention, and targeted forgetting clears rollback checkpoints.
- Add opt-in structured event outcome memory (interview/exam/project/creative), independent of emotion; retain only fixed categories/outcome labels and timestamps. Explicit recall and abstention require no model call. New clear controls work in privacy-only mode.
- Transfer style only from positive feedback across at least two compatible scenes, respecting negative evidence and explicit local preferences; correct conflicting or negated style guidance and direct-style feedback attribution.
- Retain non-text generic phrase category IDs in the bounded outcome window to recognise stock replies after restart without storing transcripts, adding model classifiers, or expanding revision budgets.
- Add 26 targeted regressions (588 offline tests) and a paired 108-turn, 12-session Qwen 3B evaluation across 190 simulated days: older milestone recall 3/3 versus 0/3, expiry abstention 2/2, unchanged 90 model calls, 11,682 versus 11,869 total Tokens; heuristic language-quality results remain unchanged. Six event-outcome probes verify four zero-Token recall/abstention answers. Report the local DeepSeek 36-turn failures and retain raw logs; no official API or human-rating claims.

## 0.13.0 (2026-12-27)

- Add opt-in contextual proactive dialogue: bounded recent event categories, open topics, relative due times, host-approved catalog extensions and public-update signals. Never store verbatim chat or arbitrary retrieved instructions in event memory.
- Compete locally between fresh event follow-ups, verified research updates and functional curiosity/positive task evaluations. Curiosity may arise automatically from unresolved autonomous research without a successful skill update; idle silence never creates emotional pressure.
- Respect per-topic muting, explicit outreach withdrawal (including privacy-only control), temporary distress-related quiet periods, event expiry, quiet hours, persistent contact pacing and crash-safe at-most-one attempt. Old schema-1 state migrates lazily and old policy behavior remains available.
- Reject or locally extract unambiguous draft scaffolding, never call a second model to repair proactive prose. Preserve proactive body checks and host transport consent enforcement.
- Add 21 new targeted regression cases and real Qwen/DeepSeek initiative scenarios with raw safe draft and simulated transport records; no new required dependencies or routine model calls.

## 0.12.0 (2026-12-27)

- After additional local DeepSeek-R1-Distill-Qwen-1.5B testing, fix an observed first-person interview-role confusion, update retired official DeepSeek model aliases to `deepseek-flash`, default ordinary official requests to non-thinking mode and permit explicit thinking configuration. Retain the full raw final-answer and Token comparison, including the failed low-budget reasoning and proactive probes; no cloud API claims.

- Add an optional persisted cognitive loop for autonomous topic selection, uncertainty/progress appraisal, evidence-backed skill learning, independently checked iteration, and time-based affect decay.
- Provide bounded HTTPS/local public research feeds, host-budget reservations, compare-and-swap skill commits, signed public-research audit bundles and safe restart behavior.
- Add consent-based proactive conversation through host transport, with quiet hours, persistent cooldown, daily caps, no-reply deduplication, pause and delivery-uncertainty handling.
- Improve emotional nuance, role-confusion repair, practical follow-ups, locally exact verbatim repetition, compact prompts and rolling optional revision budget; record model calls and token counts.
- Cache validated skill snapshots while preserving per-context graph isolation and integrity checks; use read-only cognitive snapshots and avoid constructing full contexts for active-skill lookups. No new required dependencies.
- Reconcile superseded PR #1: exact claim comparison, non-bypassable registered checkers, immutable historical skill verification, current intent, factual and provider failure regressions.
- Add literature-mapped AGI roadmap, practical background and transport examples, real-model and token-use evaluation. No claim of consciousness or achieved AGI.

## 0.11.0 (2026-12-26)

- Persist bounded, time-limited topic/emotion summaries with explicit recall, abstention, opt-out and deletion from rollback checkpoints.
- Learn explicit per-scene style preferences and bounded feedback-attributed style scores through the existing governance path.
- Detect short concept-level duplicates and optionally use a locally supplied Chinese embedding encoder; allow at most one budgeted revision and protect fact-sensitive/verbatim output.
- Track draft and remaining expression issues, final fallback, semantic similarity, per-strategy results and separately attributed feedback in a rolling outcome window. Use ongoing problem signals to adjust expression strategy scores.
- Add 15 targeted regressions and a reproducible 36-turn paired real-model comparison, including profile restarts and synthetic feedback. See [evaluation and dialogue sample](docs/long-term-dialogue.md) for limitations.

## 0.10.1 (2026-12-26)

- Refine emotional cues and transitions, preserve the prior user context for requests for wording, and retry empty promises once.
- Track recurring draft issues by scene in the existing reversible preference state. Decay the signal after clean turns.
- Rebuild rule-invalidated skills only after rechecking evidence and acceptance criteria. Exclude invalidated ancestors from rollback.

## 0.10.0 (2026-12-26)

### New functionality

- Run an opt-in persistent local learning worker with bounded polling, retry backoff, independent acceptance rules and SQLite skill recovery across processes.
- Learn context-specific expression approaches from attributed, deduplicated feedback with bounded scores, governance audit, rollback and persisted per-user state.
- Distinguish mixed or tentative emotional cues without diagnosing users. Improve gentle acknowledgement, preserve practical requests, flag blunt or dismissive expression and attempt one budgeted repair.
- Keep factual drafts and explicit verbatim/direct requests protected; do not make unsupported factual claims or store arbitrary user instructions in the expression policy.

### Reliability and evaluation

- Persist explicitly taught, bounded mixed-emotion aliases and answer narrow recall questions from the actual profile, including unknown-memory abstention.
- Distinguish near-verbatim copying of the latest user utterance from topical relevance; attempt one budgeted repair.
- Include independent acceptance-rule content in background job fingerprints and suspend active skills that fail changed or missing rules.
- Honor offline requests at the direct curiosity entry point; add Python 3.11 to CI.
- Add opt-in focused context, context-scaffold recovery and abstention for explicitly requested unverified identifiers.
- Add synthetic continuity regressions and a reproducible paired local-model evaluation with raw synthetic outputs.
- Add emotion-specific paired real-model evaluation and 27 new expression regression cases (481 local tests on Python 3.11 and 3.12).

## 0.9.0 (2026-12-26)

- Separate the sky demo from evidence-based learning. Track disputed definitions and require corroboration or a model verdict.
- Route active skills into relevant conversations as reference data. Check registered validators and restrict rollback targets.
- Distinguish current intent, quoted speech, personal aliases, factual corrections and temporary preferences.
- Update revision checks, private-mode handling, budget accounting and regression coverage.
- Migration: use response IDs returned by the dialogue layer. Use run_mock_learning_cycle for the offline sky demonstration.

## 0.8.0 (2026-12-25)

More colloquial expression and a dialogue quality self-check (from workspace say_check ideas):

- `user_relation/quality.py`: `echo_rate` (does the reply pick up the question's content),
  `overlap_with_previous` (repeat/parrot detection vs recent replies), `DialogueQualityChecker`
  reporting off_topic / repeat / long / repetitive_opener / ai_tell warnings; flags only.
- `HumanLikenessScorer` gained optional `query` / `previous`: scores echo and overlap; off-topic
  or repeated replies lose points.
- `VoiceLearner.composition` rewritten to be colloquial: stem + tail + particle + lead
  (e.g. “这搁谁身上都顶不住吧”, “啧，够折腾的”, “诶，有点意思”), not a fixed skeleton;
  `learn_from_dialogue` maps user expressions to acknowledge/pivot/close by current tone.
- Renderer `_colloquialize`: drops written connectives and stiff confirmations
  (“因此”→“所以”, “是否”→“是不是”, “尽快”→“赶紧”, strips leading 好的/收到了).
- `respond(query=...)` and `converse()` attach `quality` / `quality_warnings`;
  `converse()` learns user expressions via `learn_from_dialogue` (particles, short expressive
  sentences with intensity cues, and intent phrases like 谢谢/辛苦了/太离谱).
- User valence contagion wired end to end: `infer_user_valence` -> `converse()` -> `_step_affect`;
  composition alternates with the learned bank every other turn; composition leads no longer stack.
- Tests: 314 green, zero real tokens.
## 0.7.0 (2026-12-25)

Dialogue-driven vocabulary growth:

- `VoiceLearner.observe_user_text` / `learn_from_user_text` / `learn_phrase`: pulls short reusable
  expressions from what the user wrote (particles, short clauses) into the learned phrase bank with
  their own weights, so the AI's wording grows with the conversation instead of only a fixed list.
- `VoiceLearner.composition`: builds fresh short openers by combining tone stems and tails with
  particles; `respond()` mixes compositions in every third turn so recurring situations do not
  repeat the same sentence.
- `RelationLayer.converse()` adopts user expressions (`adopted_phrases` in the result).
- Tests: 296 green, zero real tokens.
## 0.6.1 (2026-12-25)

Chat integration and learning loop:

- `RelationLayer.converse(user_message, reply_text=None, ...)`: one chat turn over a user message;
  infers appraisal from simple affect cues (`infer_appraisal`), optionally looks up unknown terms
  under `exploration` budget, then replies locally or via `reply_with_llm`.
- `RelationLayer.reply_with_llm(...)`: calls `ctx.llm` (MockLLM/RealLLM) under an explicit `execution`
  reservation with a system prompt encoding the AI's current affect and learned tone preferences;
  records tokens and `system_prompt_hash`.
- `feedback()` now nudges the AI's affect state (liked/accepted raise valence, corrected/disliked lower it
  and raise arousal).
- `persist_state(path)` / `load_state(path)`: save/restore learned voice, lexicon and affect;
  never touches governance config.
- `ctx.call_llm` / MockLLM accept an optional `system` prompt.
- Tests: 291 green, zero real tokens.
## 0.6.0 (2026-12-25)

Learned emotion/voice + curiosity: less templated replies, feedback-driven adaptation:

- `user_relation/voice.py`: `VoiceLearner` weighted phrase bank (acknowledge / soften / pivot /
  close / self_disclose, zh+en), pick avoids recent phrases and is seeded; `feedback(signal)`
  raises/shrinks phrase weights and adjusts verbosity/warmth/directness from notes; JSON save/load.
- `user_relation/curiosity.py`: `GapDetector` (what is X / 解释一下 / 不懂 ...), `LearnedLexicon`
  with provenance and JSON persistence, `CuriosityExplorer` admitting only non-empty, licensed,
  unsuspicious definitions; `retrieval/real_sources/web_lookup.py` provides an opt-in Wikipedia lookup.
- `RelationLayer`: `feedback(response_id, signal, note=...)` emits `dialogue.feedback`;
  `curious_lookup(query/terms)` reserves `exploration` budget, emits `emotion.lexicon.learned` or
  `emotion.lexicon.rejected`; `respond()`/`express()` use learned openings/closings and report `voice`.
- `user_relation/affect.py`: multi-dimensional `blend` (relief / disappointment / frustration /
  anticipation / tenderness / gratitude) and rolling `mood`; affect dict now includes both.
- All local and deterministic (optional seed); zero extra LLM calls/tokens.
- Tests: 284 green, zero real tokens.
## 0.5.0 (2026-12-25)

Affect dynamics for more lifelike, less templated emotion expression:

- `user_relation/affect.py`: PAD-style continuous affect state with emotional inertia, contagion
  from the user's valence, decay toward a persona baseline, and bounded seeded drift; PAD-consistent
  label mapping (anger vs concern vs sadness by dominance/arousal) per Mehrabian & Russell / Russell 1980
  and EmotionIC (Liu et al. 2023, arXiv:2303.11117).
- `RelationLayer.respond()`/`express()` now advance affect per turn and emit a signed `emotion.state` event
  (valence/arousal/dominance/label/intensity/uncertainty/turn_index); repeated turns evolve instead of
  repeating a fixed sentence.
- Renderer acknowledgement openers expanded and selected by language, tone and turn variant, so the same
  situation does not always produce the same opening.
- All local/deterministic with an optional seed; zero extra LLM calls/tokens.
- Tests: 270 green, zero real tokens.
## 0.4.2 (2026-12-25)

Optimization / bug-fix patch:

- Chat entry point: `RelationLayer.respond()` does optional appraisal -> plan -> render -> style audit in one
  local call (no LLM call, no extra tokens); `express()` gained `max_sentences` passthrough.
- CJK fix: acknowledgement openers now localize (听着就沉 / 说得在理 / 懂) and no longer break or lowercase Chinese;
  sentence capitalization fixed after stripping AI tells.
- New `examples/relation_scenarios.py` with six offline dialogue/emotion scenarios (debug failure, good news,
  own mistake, uncertainty, layoff, AI-tell cleanup) and a runner test.
- Tests: 261 green, zero real tokens.

## 0.4.1 (2026-12-25)

Optimization / bug-fix patch (only the patch digit moves):

- Lighter loop: `run_mock_learning_cycle` now delegates to `run_learning_cycle` (single implementation,
  parameterized budget); removes ~100 duplicated lines and avoids drift between demo and real path.
- Zero extra-token expression: `RelationLayer.express()` runs appraisal/plan/render locally (no LLM call,
  no extra budget beyond the existing rendering lease) and emits `emotion.appraised`/`dialogue.planned`/`response.rendered`.
- More human dialogue: renderer now strips common AI-writing tells (EN + ZH), supports richer emotion labels
  (joy/sadness/anger/guilt/curiosity/satisfaction/gratitude), optional acknowledgement openers and pace tightening.
- Tests: 254 green, zero real tokens.

## 0.4.0 (2026-12-25)

Literature-driven iteration on reasoning chains, emotion simulation and human-like dialogue
(see `docs/references.md`):

- Logic chains (`reasoning/chain.py`): `ThoughtTree` (branch/score/prune/best path, checkpointed nodes),
  `StepVerifier` (step-level verification), `self_consistency` (majority vote), `apply_rules` (symbolic
  forward chaining with derivation trace), `LeastToMost`, `react_trace`.
- Emotion simulation (`user_relation/emotion.py`): OCC/Scherer appraisal vector -> emotion label +
  `ExpressionPolicy` (tone/pace/acknowledgement/avoid), `EmpathyPlanner` (ESConv-style strategies),
  `DialoguePlanner` (structured dialogue moves).
- Human-like dialogue (`user_relation/style.py`): `HumanLikenessScorer` offline proxy
  (distinct-n, length fit, personalization, engagement, sycophancy/performative penalty).
- New events: `emotion.appraised`, `dialogue.planned`; `RelationLayer.appraise_and_plan` emits both.
- Tests: 247 green, zero real tokens.

## 0.3.1 (2026-12-25)

Optimization and bug-fix pass (per versioning policy, only the patch digit moves):

- Performance: EventStore maintains incremental replay state (no full reduce on every append/bootstrap);
  `check_recorded_digests` uses the same incremental reducer.
- Channel robustness: `RealLLM.from_env` reads `CGK_LLM_MAX_RETRIES` / `CGK_LLM_RETRY_SLEEP`; transient TLS/network
  retries are configurable; `propose_and_verify` restores `ctx.llm_purpose` after reasoning calls.
- Auditability: prompt-injection rejections now emit a signed `prompt_injection.blocked` event with signal ids;
  `EventStore.export` emits the v2 bundle (`agh-cgk-audit-bundle/2.0`) with head anchor.
- Channels: QQ adapter rejects non-text message types (image/file/voice) with `message_type`; new
  `EventStore.rotate_file` archives the old log and starts a new file on the same chain semantics.
- Docs: versioning policy updated — patch `z` for optimization/bug fixes, minor `y` for compatible features,
  major `x` only for revolutionary breakthroughs.
- Tests: 235 green, zero real tokens.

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