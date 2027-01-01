# Optional native kernels (development candidate)

Python is the stable/default path. No extension import is required by an ordinary CGK installation.
The two independent ABI3 (Python 3.11+) extensions provide exact pure lexical quality measurement and
local notebook lexical counts; they do not change consent, state, ranking order, logic, or add model calls.
Use the host-side opt-in adapters described below; no performance or parity claim beyond measured fixtures.

Build with Rust and maturin (Linux evidence in this candidate only), from the repository root:

```bash
python -m pip install "maturin>=1.8,<2"
mkdir -p native-wheels
maturin build --release --locked --manifest-path native/binding/Cargo.toml --out native-wheels
maturin build --release --locked --manifest-path native/memory-binding/Cargo.toml --out native-wheels
python -m pip install native-wheels/*.whl
```

The independent optional wheels do not replace the CGK package. Users may remove them without modifying
their SQLite or profile data. Instantiate `NativeQualityBackend` only for explicit quality-kernel use;
instantiate `NativeMemoryBackend` for explicit notebook counts, or `AdaptiveMemoryBackend` to use
the conservative measured eligibility and process-local fallback latch. Default Python is unaffected.
The quality and memory ABI schema checks and fallback statuses remain part of the Python boundary.
`cargo test --locked --manifest-path native/prototype/Cargo.toml` tests the pure quality Rust crate;
`cargo test --locked --manifest-path native/memory-binding/Cargo.toml` tests the pure count helper.
