# Next-generation CGK independent candidate — checkpoint 3

This is a private research candidate on stable 1.4.0. It is not a released 2.0,
a full AGI system, or a claim of subjective emotion. All old adapters and
entry points retain their original behavior.

## Optional host entry

Use CognitiveKernel(path, principal=..., scope=..., total_tokens=...,
foreground_tokens=..., slots=..., capacity=..., protected=..., module_demands=...)
with a dedicated protected SQLite file owned by an authenticated host identity.
An existing unbound database is not adopted. The host supplies explicit resource
reservation estimates for lexicon, affect, world, planner and experience. They
are not OS cgroup enforcement. The modules are loaded lazily, then may be
evicted when idle. The old stable API and DSH integration have not been switched.

- Personal words: typed consent, explicit confirmation/source provenance,
  workspace/speaker/time/context-specific senses, ambiguity and withdrawal.
  Assistant quotes and imported examples cannot confirm a term. Direct exact
  lookup gives a short answer or clarification with zero model calls; this is
  a host-recognized intent, not general linguistic understanding.
- Affect: typed mixed emotion labels per human subject and time, separate
  assistant simulated state, conflict/expiry, explicit humor preference and
  no-humor override. Guidance is not naturalness verification.
- World: exact evidence versions, observation vs hypothesis vs independently
  verified derivative, source-scoped corrections and withdrawal, dependency
  invalidation, conflicts and bounded snapshot. No causal generalization claim.
- Decision: optional AGH public arena scores only host-evaluated, evidence-bound
  claims; preserve rejected views, abstain on unresolved evidence or ties;
  explicitly does not authorize external effects.
- Task plan: immutable dependency graph/estimated critical path, verified
  outcome receipt and at-most-once dispatch reservation, unknown recovery and
  stale invalidation. No automatic tool execution.
- Experience: actual independently verified trial receipts separated into
  training and held-out samples; failure/unknown and costs preserved, no policy
  promotion. Existing skill governance remains unchanged.

## Actual local pilot results

Official Qwen2.5-1.5B-Instruct Q4_K_M, llama.cpp b5400 CPU. No external API key.
The original four pairs (same instructions/limits, optional trusted context)
had exact private definitions 3/3 vs 0/3; on ambiguity both gave speculative
answers, so the generative path failed its abstention gate. Do not present
baseline abstention at unknown private meanings as a reasoning failure.

A new six-case direct-only retrieval pilot exercises three known/updated
private meanings plus ambiguity, cross-workspace and withdrawal. Local
typed intent 6/6, 0 model calls; plain local Qwen 1/6 exact rubric with no
access to private records, some appropriate abstentions on missing facts.
This verifies the scoped retrieval path, not broad superiority.

Four actual role/affect model pairs: all narrow literal checks pass, but
the extra generic hint caused verbosity and invented agenda remains on both
arms. Naturalness is unverified. Keep hints optional; avoid duplicate
instructions. A narrow explicit draft repair removes unsupported agenda
sentences without inventing replacements; no claim of full semantic guard.
Two actual fictional humor pairs: scoped private phrase appears/meaning
recalled on augmented arms; no explicit joke marker in stressed arm.
Neutral replies are valid. Natural timing and general token economy remain
unverified, do not enable automatically.

Real local integration: old CGKContext/RealLLM on the loopback llama.cpp
HTTP server, composed with new optional Scheduler and CognitiveKernel.
Actual one call received reported 21 prompt +11 completion =32 tokens,
durable new ledger 32/1000, same operation refused a second call. Exact
private lookup used zero calls. No provider money, no real external tools.
First cross-command loopback attempt was refused; same-command server test
succeeded. Evidence preserved in private checkpoint.

## Remaining before 2.0 acceptance
- Integrate and independently verify prior candidate role/fact repair source
  once recovered, existing DSH/host compatibility, actual general dialogue
  quality with human independent evaluation and matched costs.
- Predictive learning/concept formation, realistic separate training/holdout
  experiments, evidence-grounded transfer and bounded validated policy updates
  remain not complete; no self-promotion or permission gain.
- Real pressure/foreground fairness/OS controls, real Windows packaging and
  long-running recovery, general <=5% ordinary token goal, no default native
  switch until proven. Stable version and main untouched.

## Checkpoint 4 — bounded transfer and prediction evidence

The new learning module induces only host-verified condition-to-method
rules from separate training receipts, checks minimum support across distinct
domains, rejects known counterexamples and unknown measurements, and guards
novel contexts. One/two-condition candidates are staged in the existing
SkillGraph without verification, activation or changes to update leases.
Frozen manifest, input-digest and receipt separation prevents direct
training-data reuse; actual independence still depends on the host/evaluator.

A predeclared fictional data-cleaning experiment executed actual Python
methods, independently checked against a separate reference implementation:
16 original training cases, 24 initial held-out cases, 24 distinct new
calibration cases, 24 new held-out cases. First unguarded control: 12 correct,
12 wrong. Guarded rule: 12 correct, 12 abstentions. With independent added
calibration, 24/24 on unseen domains; previous guarded rule on same new set
12 correct/12 abstained, best fixed method 6/24, strong explicit baseline 24/24.
This is evidence of a limited strategy-induction mechanism, not superiority
over a strong programmed baseline and not a model capability benchmark.
The original raw receipts/frozen decisions were verified after adding
stronger exact input-digest separation; no repeated evaluation execution.

The world prediction archive preserves a forecast before its horizon,
rejects already-known target facts and requires later direct observed
evidence, independently approved by the host. Error/match/unknown receipts
and post-revocation staleness are visible; no causal or autonomous policy
promotion claim. A real local file line-count mismatch fixture verifies the
mechanism, not predictive intelligence.

The local admission queue now prioritizes foreground capacity, ages waiting
background tasks within protected limits, rejects expired requests, bounds
epoch identities, and allows only explicitly checkpoint-safe local compute
to yield. No OS-level preemption, guaranteed background progress under full
load, or external action replay.

One-pass dialogue review removes adjacent exact repeated long clauses only
and checks literal contract/grounding flags without a second model call. A
protected literal/code request stays untouched. An explicit host-confirmed
agenda drafting scope may remove unsupported sentences. The new Qwen pilot
retains failures and no-ops; a discovered missing agenda phrase was added
as a regression, not relabeled as independent test success. Fold human
naturalness/semantic evaluation into any eventual promotion gate.

## Further host/cost candidate
The separate DSH next-word plugin is default-closed and read-only, bound to
host-configured principal/workspace and explicit <=64 term allowlist. No
automatic context or learning, no model call or group access. Existing DSH
entry point is untouched. Actual native host acceptance is separate.

DurableCostHistory derives token samples from settled receipts in the same
budget DB, separately observing host latency, with bounded history and model/
task/version/warm-cold isolation. Unknown charge cannot train it. Optional
cost-informed Scheduler ranks using empirical costs while retaining the
original hard reservation and quality gate. Predictive generalization,
long-run utilization and native performance must still be evaluated.

## Checkpoint 6 — actual process recovery and evidence-aware local review

The optional host kernel supports an atomic recovery transition for an exact
host-supplied set of dispatched steps after a worker is confirmed stopped.
All requested steps must belong to the same bound plan/scope and already be
dispatched or unknown. No live worker cancellation, inferred worker ownership,
automatic retry, or permission expansion is implemented. An actual subprocess
test creates a local report, is killed before recording the outcome, and then
reopens the kernel. An independent content check and hash receipt settle only
the verified report; the unknown independent branch and its downstream effect
remain blocked. The original file is not written twice.

The optional one-pass reviewer accepts bounded prior authenticated user text
for local grounding checks; it does not add context to a model request.
An explicitly opt-in critical gate can withhold ordinary reply candidates with
existing critical heuristic flags. It never generates a substitute or claims
a withholding is a successful answer; protected text is unchanged. Broad
semantic accuracy, emotional naturalness and human preference remain separate
release gates, including false positives. Defaults do not change.

## Checkpoint 7 — durable learning and scoped role contracts

An explicitly configured training module retains only bounded independently
verified training receipts, tied to the host principal and workspace. Ingestion
is atomic; repeated exact receipts are idempotent, conflicting identities/input
digests or holdout receipts are rejected. The archive checks canonical payload
hashes on retrieval, limits retained rows and bytes, and supports withdrawal
tombstones for the exact receipt/case/input identities. The host must still
authorize collection and independently verify outcomes; receipt hashes are not
external attestations. Withdrawal does not recall a copy already exported by
the host. Fitting a fresh candidate across process restart is separate from
verification/promotion; no new operational permissions or automatic defaults.

A real file-check pilot uses generated JSON, CSV, ZIP and SQLite test artifacts
with data derived from measured local-model receipt fields. Twenty-four training
cases across JSON/CSV select a rule by the explicit task acceptance contract.
A new OS process reopens and reinduces the exact same rulebook, freezes
predictions, then checks 24 distinct ZIP/SQLite fixtures read-only. Candidate
24/24 with zero false ready and eight full digest checks; fixed open-only 20/24
with four false ready, fixed full digest 20/24 with 16 digest checks. A strong
explicit contract rule also scores 24/24 with eight checks. Zero model tokens;
no claim of advantage over that strong rule, production file safety or general
intelligence. Existing SkillGraph candidate remains inactive.

An explicitly send-ready draft frame now flags a narrow assistant-to-user
metanarration/role-reversal pattern. The earlier actual failed role example is a
regression; it is withheld, not automatically rewritten or counted as a new
independent correct answer. Default frames and prior contracts stay compatible.

## Checkpoint 8 — capacity-aware pre-dispatch fallback

An explicitly enabled scheduler now tries a second already quality-approved,
authorized and evidence-supported route only if local capacity preparation
fails before reaching the durable provider meter. It deducts time already
spent on failed preparation from the host estimated deadline. New module
bundle preparation releases only newly created idle modules on failure;
existing cached/active modules remain unchanged. Failed disposal stays
quarantined and requires reconciliation. No fallback occurs after provider
dispatch, unknown charge, tool error, or uncertain completion. Defaults stay
unchanged and the scheduler still does not enforce OS-level hardware limits.

A three-worker actual local hash-check pressure trial reserved 70/100
advertised memory units for background and left three local foreground slots.
Fixed cheapest route denied 384/384 before any work, whereas optional
resource fallback executed 384/384 and independently verified all results;
zero model tokens, no duplicate work, full ledger conservation and release.
The direct preselected feasible route also verified 384/384. The measured
wall/P95 figures were from separate trials under different host load, not a
stable speedup or real OS capacity enforcement.

Native DSH private memory tool description and optional current turn
binding are independent from stable plugin defaults. Current-turn binding
uses exact owner-approved words/tags and direct user event, no older history,
model-suggested context authority, new state or broad inference; unsupported
turns are refused. Actual natural-language tool-selection trial outcomes are
preserved separately, including model omissions and refusal. This is not a
guarantee that arbitrary models will correctly select tools in a normal
conversation.

## Checkpoint 9 — actual receipt-based adaptive routing

The optional adaptive scheduler obtains all route estimates in one bounded
transaction. Each historical token sample is checked against its actual
settled ledger receipt before it can influence selection. Cold/warm, route
family, model and version keys remain separate. Insufficient history uses
the original host bounds, and a measured estimate never shrinks a hard
reservation or relaxes quality/evidence/authorization. After actual settled
execution, explicitly authorized local observation can record elapsed
scheduler time. Mixed failed-preparation paths, unknown usage and failed
receipts do not train normal route costs; a recording error cannot replay or
invalidate an already completed operation. No automatic activation.

Native DSH current-turn binding now distinguishes actual direct user input
from official host-generated runtime context (ignored without parsing).
Only the unique owner-approved quoted term and explicit contextual tags in
the direct user request are used, even if a model chooses an incorrect
argument. The Python result binds the exact term and meaning; corrected model
arguments are explicitly identified to the subsequent model step. Both
unknown and multiple/negated contexts stay conservative. This is narrow
private recall, not a general intent classifier or naturalness proof.

## Direct host recall entry point

An optional explicit `CognitiveKernel.recall_text` path recognizes a single
quoted owner-approved term and factual current context tags from authenticated
direct user text. No model, tool-selection dependency, inferred speaker,
external lookup or automatic learning. A missing contextual distinction
returns the existing local clarification; nonmatching or multi-term text
returns None so the host can use its usual path. It is not automatically
inserted into DSH or the stable host. Tests compare 220 narrow identical
Python and JavaScript input parses; this does not establish broad semantic
understanding.

## Checkpoint 11 — evidence-bound task dispatch and outcome retention

A host-authorized pending step may now bind a frozen set of exact evidence
claims. Ordinary dispatch cannot bypass a guarded step. The guarded dispatch
rechecks the current known world snapshot and marks the step dispatched in
one local SQLite transaction; revoked, superseded or conflicting evidence
and older known snapshots fail closed. This is local dispatch preparation,
not authorization or atomic execution of external side effects.

An explicitly verified step outcome may atomically retain a matching
experience trial with the same receipt. Duplicate retries are idempotent,
conflicting sample identities roll the transaction back, and a stale step
is not promoted as a measured success. Explicit later task invalidation
marks its linked experience trial unknown for capability assessment without
erasing the historical receipt. No model execution or automatic policy update.

Actual integrated local test: a file's observed SHA is changed; AGH rejects
the stale perspective, the original guarded task remains pending, a new
approved evidence-bound task reads the corrected local file and verifies
its contents and count. The matching task/experience receipt is retained
once. Tests exercise rollback and invalidation. This is bounded host
coordination, not arbitrary autonomous task acquisition.

A send-ready draft style replacement is opt-in only. A six-pair real local
model trial uses the same inputs, decoding bounds, and model. Literal gate
3/6 to 6/6; total model tokens 412 to 446 (+8.25%). Manual inspection exposes
material semantic failures that the literal gate missed (actor inversion,
invented recipient, requested size reversal). It also flags a legitimate
negation in the baseline. Do not activate or claim improved naturalness
from these literal scores; the candidate requires semantic validation.
Ordinary chat receives no additional style instruction.

## Repeated-use candidate learning

The optional private lexical candidate retrieval groups only distinct
host-approved direct user observation sources and current context tags.
Repeated source revisions, assistant quotations and imported examples are
not independent support. The candidate requires minimum distinct sources
and temporal span; conflicts, existing confirmed meanings and bounded
history overflow do not silently revise known meanings. Withdrawal removes
its evidence. Even a high-support candidate is never returned as a
confirmed meaning: owner confirmation is separate. The model-background
pilot uses frozen fictional examples and an independent fixture rubric,
retains raw results, and does not automatically promote anything.

## Multiprocess budget pressure

Eight real local processes used one SQLite ledger for 2,800 bounded
synthetic operations. The declared test budget was 2,400, with 800
protected foreground units and five local dispatch slots. Foreground
admitted all 700 (658 settled, 42 unknown); background admitted 1,506
(1,413 settled, 93 unknown), denied 594 for budget, no slot-timeout
denials. All 135 unknown reservations remained charged until separate
known fixture reconciliation and restart; full independent ledger audit
matched before and after. Wall time 37.247s on this host. These are
synthetic token charges, not real provider calls or actual OS caps.

## Optional semantic review and indexed world snapshot

Explicit send-ready drafts can carry a host-owned bounded action contract:
literal alternatives per target, actor/action/target co-occurrence in one
clause, exact forbidden phrases and narrowly adjacent simple-negation
exceptions. This catches the observed actor-omission and size-direction
regressions without another model generation; it withholds rather than
inventing a replacement. It is not syntactic or general semantic proof.

Prediction registration and evaluation now bind world evidence and receipts
to one local transaction in the same protected database. A concurrent
actual SQLite writer test verifies that a later observation cannot interleave
with registration; older standalone resolver APIs are preserved. The public
unbound read snapshots release their transaction before evaluation as before.

An opt-in indexed resolver reads all revisions of requested slots and the
complete reachable dependency-slot closure in one immutable SQLite snapshot.
Bound excess defers. 120 matched differential requests cover revisions,
conflict, hypothesis, missing evidence, cross scope and withdrawal; a
large unrelated synthetic scope is no longer a reason to defer a small
exact indexed read. The existing full-scope path is unchanged by default.
Actual latency comparison remains a separate gate.

A new scoped style replacement trial is running on publisher-hash-verified
official Qwen3-4B Q4_K_M. The ordinary unresolved case shares one actual
provider generation with identical style. Do not infer naturalness from
literal/role indicators or switch defaults.

## Checkpoint 13 verified results

93 paired indexed reads over 8,141 synthetic SQLite rows matched the existing
reference exactly. Local P95: one slot 143.56 to 2.47 ms, eight slots 116.19
to 5.85 ms, 32 slots 114.89 to 7.52 ms. Not a real conversation latency
measurement, and the default query path is unchanged.

Qwen3-4B actual local 15 generations: draft literal 4/4 to 3/4, tokens
280 to 315; emotional reply literal 2/3 to 0/3, tokens 253 to 377.
Two candidate replies truncated, one invented prior worry. The size
candidate unnecessarily repeated a negation; the thanks candidate used a
singular addressee. Baseline also exhibited canned wording, advice or
English. Literal counts do not represent semantic/naturalness quality.
The ordinary unresolved prompt was identical and ran once (55 tokens).
Do not promote the scoped style replacement.

## Explicit contextual emotion transitions (opt-in)

The host may explicitly link confirmed self-reports within a verified
context and episode. The new report must refer to an earlier known report
in that exact identity and episode. Independent reports can conflict;
later timestamp alone is not enough to infer a change. Both effective and
known times are respected. Linked older states never silently become the
current state when the head expires or its source is withdrawn. Withdrawal
erases the emotion/intent payload and retains a structural tombstone.
Inferred and simulated emotions cannot become a person report. The
original general affect timeline and dialogue route are unchanged.

A narrow contextual guidance endpoint returns only the authorized speaker's
current intent and supporting event IDs, without a model call. A separate
optional suffix can add a brief intent to the host's existing style only
when the host explicitly verifies that relevant context has not already
been stated. No side effect, no new authority, no mood diagnosis, no source
text or evidence ID presented to the model. Actual output quality and cost
remain independent gates; no automatic activation.

Checkpoint 14 actual 4B contextual intent pilot: 8 provider calls, 461
tokens. Three hidden-context pairs 153 to 174 tokens (+13.73%), two
identical shared calls with unrelated or already-stated intent. The
listening candidate was a terse single word instead of baseline refusal;
advice remained generic, celebration correct in both. No truncation in
these cases, but no human naturalness gain established. Keep disabled.

## Indexed decision and transactional task dispatch

The explicitly selected indexed world read is now available to the actual
AGH adapter and local guarded task dispatch. Both select the complete
relevant dependency closure under a single snapshot. The direct read
releases its transaction as before; dispatch retains the same SQLite
transaction through verification and state transition. Historical known
times cannot authorize dispatch. More than 64 requested decision slots
defer together rather than split inconsistent snapshots. Scope/receipt
checks and external-action prohibition remain unchanged.

Actual local AGH arena and SQLite fixture benchmark: 8,064 synthetic
records, 31 paired reads for each of 1/8/32 slots. Including arbitration,
all 93 full decisions including rejected perspectives match the original
reference. P95 120.85 to 1.03 ms, 154.23 to 5.12 ms, and 156.18 to 7.78
ms respectively. This is local synthetic-data evidence, not a model
reasoning latency or general task accuracy proof. An actual benign local
file read with protected snapshot succeeds in a scope larger than the
previous full-scope limit; stale and contradictory plans stay pending;
the indexed transactional test blocks a competing real SQLite writer.
No model calls and no default switch.

## Read-only cross-language contextual host preflight

The separate optional Python CLI and Node host adapter are not registered as
an agent tool or global prompt hook. A trusted host must bind an exact private
session, current direct-user reply, explicit hidden-context need, owner,
scope, approved episode, and maximum age (at most seven days). Neutral drafts,
quoted/imported or runtime context, other sessions, already explicit requests
and unapproved episodes do not start the child. The Python process opens only
an existing canonical read-only database and checks owner and current state
under one snapshot. It returns one of four bounded generic intent suffixes or
nothing, without messages, emotional measurements, source IDs, writes, model
calls or new authority. Node forwards no provider secrets and checks the
response vocabulary. No automatic DSH registration, no change to stable
plugin, no quality-proven activation. The host is responsible for actually
authenticating source kind and session; this is not a quote classifier.

### On-demand AGH imports

The opt-in kernel no longer eagerly imports AGH just to construct a local
workspace, query a personal term, or retrieve a verified affect episode.
Recommendation imports the actual AGH dependency only on use; optional
training construction similarly defers the skill/learning stack.
Previously importable helper aliases are preserved. The private read-only
word/context subprocess entrypoints now use lightweight cognitive modules.
Original adapter entrypoints remain compatibility shims. Stable DSH
plugin and all model/authorization policies remain unchanged.

## Explicit personal lexical alias evidence

An owner-confirmed alternate spelling/abbreviation can link to one specific
confirmed direct sense and its original live source chain. This is an opt-in
local query, not inferred synonymy, word embedding similarity, or general
slang understanding. Context, identity and both times are checked together.
Existing direct/ambiguous meanings are never overridden by the alias route.
Aliases cannot chain; conflicting equally specific links abstain. The target
must still resolve through at least one original supporting source chain.
After withdrawal, a newly invented source with the same sense identifier
does not resurrect the old alias; explicit new link confirmation is required.
The optional lookup bounds relevant history and defers rather than return
partial evidence. Original direct query and host integrations do not
automatically enable aliases.

## Narrow background definition extraction (research)

An explicitly authorized host can consider whole direct conversation
statements of two quoted definition forms. Context must already be verified
and explicitly present; quoted/imported/draft or unsupported prose does
nothing. The locally extracted meaning is an unconfirmed observation only,
with a deterministic pending sense ID, exact source and times. Repeated
independent source evidence over time may create a candidate; same-source
duplicates, conflicts and withdrawals remain governed. No model call, raw
transcript storage, automatic confirmation, or automatic policy activation.
Open-ended examples outside these exact forms require separate verified
model research and independent acceptance. A frozen fictional adaptive
pilot compares a single actual model request on each case with a local
candidate/abstention preflight, reusing identical model payloads where needed.

Checkpoint 19 actual frozen local Qwen3-4B: 6 calls/777 tokens. Candidate
preflight would require only two of the same calls (253 tokens), not a
separate production measurement. Two explicit definitions and two correct
unsupported/conflict abstentions yielded 4/6 candidate exact outcomes.
Baseline exact canonical JSON value was 0/6; manual inspection identifies
four semantically correct paraphrases, two guesses. The two implicit
candidate examples were correctly rejected by the strict exact retention
rubric, despite plausible paraphrases. No promotion.

## Quarantined model meaning proposals

The optional private research collection can retain a model proposal with
distinct authenticated direct source IDs and exact unique spans, current
scope/context/timestamps and model receipt. Citation integrity does not
prove a semantic conclusion. Only marker IDs and hashes are stored, not
verbatim source/quote. The generated candidate is separate from personal
word memory and unconfirmed observations; even a separate explicit
independent review never makes it a confirmed meaning or enables it.
Normal retrieval and repeated-use candidates do not see this collection.
Withdrawal atomically removes all proposal payloads and sources while
retaining identity/receipt tombstones, and review receipts cannot be reused
as generator receipts. No automatic tool action, authority, or promotion.

Checkpoint 20 actual local Qwen3-4B citation pilot: 3 calls/428 tokens,
three structurally valid candidate receipts with actual source binding.
All three candidate meanings were incorrect or failed conflict abstention;
independent fictional fixture review rejected all three. No normal recall
or confirmed meaning. Citations alone cannot verify interpretation.

## Local priority queue and metered execution composition

An opt-in `QueuedScheduler` joins the existing local admission queue with
the actual durable metered scheduler. Each job declares a conservative
resource vector covering its frozen eligible route candidates. The queue
holds that lease once through preparation/dispatch/settlement; selected
routes must fit it, not double-reserve. Foreground priority and reserved
capacity remain protected; waiting tasks can expire or cancel. The actual
preparation duration is checked before dispatch. Active external calls
are never preempted or replayed.

Initial real four-thread synthetic hash pressure completed 239/240 tasks;
a controlled reproduction identified an independent durable-slot denial
even when local admission had space. A new explicit pre-reservation
denial signal and absence-of-durable-attempt check permit only bounded
local queue deferral, with backoff/deadline. A provider raising the same
error cannot trigger replay because its dispatched/unknown lease exists.
Subsequent actual 240-task runs completed every hash once, zero model calls,
zero budget breach, and all durable receipts settled. Controlled regression
explicitly exercises a denied reservation and retry, while the measured
final run happened to see zero such deferrals. This is local reservation
accounting, not physical resource enforcement or remote cancellation.
