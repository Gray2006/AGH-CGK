"""P1 throughput benchmark: event writes and diversity cache."""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agh_cgk.events.clock import FakeClock  # noqa: E402
from agh_cgk.events.signing import EventKeyRing  # noqa: E402
from agh_cgk.events.store import EventStore, make_event  # noqa: E402
from agh_cgk.skills import DiversityGate  # noqa: E402


def _payload(i: int) -> dict:
    return {
        "question_id": f"q-{i}",
        "trigger": "curiosity",
        "question": f"question {i}",
        "expected_info_gain": 0.5,
        "exploration_budget": {"compute_units": 1, "wall_ms": 10, "usd": 0.01},
    }


def bench_store(n: int, *, path: Path | None) -> dict:
    ring = EventKeyRing({"cgk": b"bench-secret"})
    store = EventStore(path, ring, "cgk", clock=FakeClock())
    latencies: list[float] = []
    start = time.perf_counter()
    for i in range(n):
        event = make_event(
            event_type="question.created",
            session_id="bench",
            agent_id="a",
            purpose="exploration",
            payload=_payload(i),
            idempotency_key=f"k-{i}",
        )
        t0 = time.perf_counter()
        store.append(event)
        latencies.append((time.perf_counter() - t0) * 1000)
    elapsed = time.perf_counter() - start
    ordered = sorted(latencies)
    p99 = ordered[min(len(ordered) - 1, int(len(ordered) * 0.99))] if ordered else 0.0
    return {
        "events": n,
        "persisted": path is not None,
        "events_per_sec": round(n / elapsed, 2) if elapsed > 0 else 0.0,
        "mean_ms": round(statistics.mean(latencies), 4) if latencies else 0.0,
        "p99_ms": round(p99, 4),
        "elapsed_s": round(elapsed, 3),
    }


def bench_diversity(n: int) -> dict:
    gate = DiversityGate()
    text = (
        "Rayleigh scattering happens when sunlight meets air molecules; does that explain the blue sky? "
        "Shorter wavelengths scatter far more, but violet is absorbed less than blue is. "
        "However, human eyes are more sensitive to blue, so the sky reads blue although violet scatters too."
    )
    start = time.perf_counter()
    for _ in range(n):
        gate.check(text)
    elapsed = time.perf_counter() - start
    stats = gate.cache_stats()
    return {
        "checks": n,
        "elapsed_s": round(elapsed, 4),
        "checks_per_sec": round(n / elapsed, 2) if elapsed > 0 else 0.0,
        "cache": stats,
        "cache_hit_rate": round(stats["hits"] / n, 6) if n else 0.0,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--events", type=int, default=200)
    parser.add_argument("--persist", action="store_true")
    parser.add_argument("--diversity", type=int, default=2000)
    parser.add_argument("--out", default=str(ROOT / "docs" / "reports" / "throughput_report.json"))
    args = parser.parse_args()
    import tempfile

    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "bench.jsonl" if args.persist else None
        store_metrics = bench_store(args.events, path=path)
    report = {
        "store": store_metrics,
        "diversity": bench_diversity(args.diversity),
        "targets": {"events_per_sec_min": 50, "p99_ms_max": 100},
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
