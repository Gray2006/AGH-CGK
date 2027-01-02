"""Paired actual local SQLite snapshot benchmark with synthetic evidence."""

import argparse
import hashlib
import json
import random
import sqlite3
import statistics
import time
from pathlib import Path

from agh_cgk.cognitive.world import Fact, WorldLedger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "report.json").exists():
        raise RuntimeError("preserve prior benchmark")
    path = root / "world.sqlite"
    world = WorldLedger(path)
    slots = []
    for i in range(64):
        leaf = Fact(f"leaf-{i}", "private", f"item-{i}", "state", "work", "ready", f"source-{i}", 1, 1)
        world.record(leaf, authorized=True)
        derived = Fact(
            f"derived-{i}",
            "private",
            f"summary-{i}",
            "status",
            "work",
            "verified",
            f"analysis-{i}",
            2,
            2,
            kind="verified",
            dependencies=(leaf.event_id,),
            verifier=f"check-{i}",
            receipt=f"receipt-{i}",
        )
        world.record(derived, authorized=True)
        slots.append(derived.slot)
        if i % 5 == 0:
            world.record(
                Fact(f"revision-{i}", "private", *leaf.slot, "changed", leaf.source, 3, 3, replaces=leaf.event_id),
                authorized=True,
            )
    # Synthetic unrelated rows, fixture creation not part of lookup timing.
    with sqlite3.connect(path) as db:
        db.executemany(
            "INSERT INTO world_facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                (
                    f"extra-{i}",
                    "private",
                    f"unrelated-{i}",
                    "value",
                    "work",
                    "x",
                    f"extra-source-{i}",
                    1,
                    1,
                    "observation",
                    "[]",
                    None,
                    None,
                    None,
                )
                for i in range(8000)
            ),
        )
        count = db.execute("SELECT COUNT(*) FROM world_facts").fetchone()[0]
        query_plan = db.execute(
            """EXPLAIN QUERY PLAN SELECT * FROM world_facts
            WHERE scope=? AND subject=? AND relation=? AND context=? AND effective_ms<=? AND recorded_ms<=?""",
            ("private", "summary-1", "status", "work", 4, 4),
        ).fetchall()
    rng = random.Random(29)
    report = []
    for n in (1, 8, 32):
        old_times = []
        new_times = []
        digests = []
        for i in range(31):
            selected = tuple(rng.sample(slots, n))

            def run(fn, selected=selected):
                start = time.perf_counter_ns()
                result = fn("private", selected, effective_ms=4, known_ms=4)
                return result, (time.perf_counter_ns() - start) / 1e6

            if i % 2:
                new, b = run(world.resolve_indexed_many)
                old, a = run(world.resolve_many)
            else:
                old, a = run(world.resolve_many)
                new, b = run(world.resolve_indexed_many)
            assert old == new
            old_times.append(a)
            new_times.append(b)
            digests.append(hashlib.sha256(json.dumps(list(old.items()), sort_keys=True).encode()).hexdigest())
        report.append(
            {
                "slots": n,
                "pairs": 31,
                "old_p50_ms": statistics.median(old_times),
                "new_p50_ms": statistics.median(new_times),
                "old_p95_ms": sorted(old_times)[29],
                "new_p95_ms": sorted(new_times)[29],
                "exact": True,
                "result_digests": digests,
            }
        )
    result = {
        "synthetic_rows": count,
        "actual_sqlite": True,
        "query_plan": query_plan,
        "measurements": report,
        "model_calls": 0,
        "default_changed": False,
    }
    (root / "report.json").write_text(json.dumps(result, indent=2))
    print([{k: v for k, v in x.items() if k != "result_digests"} for x in report])


if __name__ == "__main__":
    main()
