# Phase 8 local integration candidate (not a release)

This tree is based on AGH-CGK 1.4.0 plus the approved later main-branch branding. All prior isolated
experimental patches were applied incrementally; no official tags/releases or remote repository changed.
The existing standard install continues to pin the original stable AGH Git revision. Normal CGK installation
does not need Rust or a local model.

## Candidate dependency resolver (local, explicit)

This unpublished local experiment can instead use the independently source-built **AGH 5.16.0** wheel.
No other AGH version has been declared compatible by this variant. Build the CGK resolver variant in a
separate output directory (do not mix wheels of the same version with different metadata):

```bash
python scripts/build_local_candidate.py --output ./local-candidate-wheels
# Put the exact tested source-built AGH 5.16.0 wheel in the same directory.
python -m venv .venv-candidate
.venv-candidate/bin/python -m pip install --find-links ./local-candidate-wheels ./local-candidate-wheels/agh_cgk-1.4.0-py3-none-any.whl
.venv-candidate/bin/python -m pip check
```

The script verifies the original Git pin, uses a disposable source copy and replaces only the dependency
declaration with the exact `agh-gestalt==5.16.0` constraint. Wheel building uses `--no-deps` only to build a
single distributable; installation above uses normal pip dependency resolution. Do not publish the local
variant or conflate it with the official same-version package. Use a clean environment, and verify the
supplied wheel SHA-256 from the acceptance receipt.

## Explicit experimental options

- Native kernel setup and rollback: see [native/README](../native/README.md).
- Durable paired review requires grounded dialogue and longitudinal feedback opt-in and preserves only
  validated restart fences; not evidence of real-model quality gains.
- `progress_preferences=True` supports a finite, explicit Mandarin reporting order correction and a
  named exhibition exception; separate local version and bounded hashed provenance. Revocation is explicit;
  this is not general semantic learning. No extra model calls for the admitted commands.
- Add `structured_progress=True` for the separate `RelationLayer.structured_progress_report` API.
  The trusted host supplies immutable `HostProgressFacts`, exact caller-verified factual slots, source ID,
  verification flag and SHA-256 of canonical slots. The checksum only binds bytes; host must independently
  verify truth and authority. Explicit supported scope and current-turn order override are supplied by the
  caller, not guessed from free text. Output preserves fact strings and changes section order, with no
  learning/model call or effect on ordinary dialogue. The API is disabled by default and refuses privacy-only
  calls. It returns plain text plus typed sections, not safe markup.

Phase7's actual local-model state-present and state-masked report pairs tied at 2/4 and included a factual
error; this integration does not reinterpret that failure as a model improvement. All deterministic tests
are synthetic; no real private data or user settings used. Keep original state on rollback and work on a copy.
