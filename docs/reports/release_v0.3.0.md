## v0.3.0 — 2026-12-25

Research-driven iteration. See [docs/references.md](https://github.com/Gray2006/AGH-CGK/blob/main/docs/references.md) and [docs/phase3_acceptance.md](https://github.com/Gray2006/AGH-CGK/blob/main/docs/phase3_acceptance.md).

- Conformal predictive intervals in `BudgetEstimator` (Angelopoulos & Bates 2023, arXiv:2107.07511).
- RFC 6962 transparent log: domain-separated Merkle tree, audit/inclusion paths, consistency proofs, signed tree heads.
- Indirect prompt-injection screen on retrieved content (`retrieval/injection.py`), untrusted wrapping, instruction hierarchy (OWASP LLM01:2025; Greshake 2023; Instruction Hierarchy 2024; CaMeL 2025).
- Capability attenuation for UpdateLease (Macaroons NDSS 2014 / Biscuit style): narrow-only delegation with verifiable parent digests.
- Distinct-n diversity metric (Li et al. 2016); signing-key rotation on `EventStore`.
- 229 tests, zero real tokens.