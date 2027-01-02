# Next-generation runtime — independent candidate, checkpoint 1

Baseline: CGK main 30e07585ca817270d17597eae67e02d103a71f77, stable version 1.4.0.
The existing Python API, dependency pin, runtime defaults and source are unchanged.
No release, migration or automatic enablement. Separate protected database per
principal and budget epoch, managed by the host. Never grant execution or
learning authority from a resource lease. Do not reuse an operation ID for a
different request. An authorized host owns receipt verification.

Implemented opt-in:
- Durable token reservation, foreground capacity, slots, one-time dispatch,
  unknown-charge reconciliation, idempotent settlement and fail-closed overruns.
- Deterministic four-tier route selection, rejects missing evidence/permission,
  insufficient quality, budget or deadline. Inputs require independently
  assessed quality and conservative bounds; no provider calls.
- Bounded scoped immutable artifacts and separate warm/cold cost histories.
  Exact current authorization/evidence revisions supplied by host.
- MeteredRuntime wrapper may surround the existing CGKContext.call_llm.
  It does not change old AGH authorization, budget or model code. For a missing
  authoritative receipt the reservation stays outstanding; estimated usage
  is not a verified invoice. No replay after a dispatch or unknown result.
- Optional Rust C ABI v1, Python fallback. Use only a trusted host-selected
  compiled library. Bridge benchmark includes validation and conversion.

Build and verify on Linux (Windows native library compatibility still to test):

    cargo test --manifest-path native/scheduler/Cargo.toml --offline
    cargo build --release --manifest-path native/scheduler/Cargo.toml --offline
    CGK_SCHEDULER_NATIVE="$PWD/native/scheduler/target/release/libcgk_scheduler_native.so" python -m pytest
    python scripts/benchmark_runtime_routes.py native/scheduler/target/release/libcgk_scheduler_native.so

The initial synthetic ranking benchmark found no end-to-end native speedup
at 4, 32, 256 or 4096 rows. Keep Python default; no blanket Rust conversion.
Rust 1.101.0 compiled locally with official component SHA256 checked.
SQLite ledger currently scans historical rows at admission; next optimize
with transactional counters and independent recomputation, rather than
claiming lower latency without stress measurements.

Remaining phase 1 work: resource units beyond tokens and local slots,
reference-counted module dependency/lifecycle, accurate resource monitoring,
scope/permission binding at host boundary, predictive cost acceptance and
real provider receipt ingestion. Current cost history is bounded in-memory
and not a learned policy; current cache is not a persistent permission service.
Phase 2+ (world, semantic/affective learning, task graph, AGH evidence sharing,
independent policy evaluation and real model tests) not yet implemented in
this candidate. Merge prior independently validated perspective/revision
fixes carefully; no overlap with original chat source until reviewed.

## Checkpoint 2 — aggregate ledger, local resources, and explicit scheduler

The opt-in candidate now maintains exact arbitrary-precision aggregate counters in
the same SQLite transaction as every lease transition, with an indexed
unreconciled query. Existing checkpoint-1 databases migrate by independent full
recomputation. Every open and explicit audit reconciles; discrepancies fail
closed. No original stable database is migrated. Downgrade requires the preserved
snapshot or audited conversion; an old writer cannot maintain the new counters.

Host-local resource reservations cover advertised CPU units, memory bytes, GPU
units, GPU memory bytes, and local slots; reserve all dimensions atomically.
They are **reservation accounting**, not OS enforcement or a claim about remote
provider hardware. Module factories are trusted registrations with immutable
versioned dependency keys; lazy load, active reference counts, safe explicit
eviction and conservative failure quarantine. Actual task preemption, fairness
and real OS resource enforcement remain unverified; do not claim them.

Scheduler.run composes the host-approved route, local capacity, registry and
existing durable budget; unknown settlement is returned distinctly. Independent
paired policy review requires identical frozen case/evidence/model/environment/
budget/deadline, unique execution receipts, separate warm/cold groups,
no per-case regression or critical failure, a minimum quality floor, and the
ordinary 5% token-growth target by group. No automatic policy promotion.
These checks test supplied host observations, not an actual model's judgement.

Synthetic reserve+cancel benchmark (60 paired repetitions per history size):
10,000 historical rows: P95 9.2954 ms -> 0.778 ms; 50,000 rows:
64.656 ms -> 2.7656 ms. Empty history P50 rose 0.3089 -> 0.3775 ms.
Do not generalize these figures to model or conversation end-to-end latency.
See scripts/benchmark_runtime_ledger.py, and the private evaluation checkpoint.

Remaining: integration into actual host-selected production path with
verified receipts, independent real workload, module pressure/eviction policy,
fairness/preemption and phase 2–6 cognition/learning. All new modules remain
opt-in; stable version stays 1.4.0.
