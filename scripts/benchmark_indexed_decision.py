"""Actual AGH arena plus SQLite shared evidence; synthetic benchmark, no model."""

import argparse
import hashlib
import json
import sqlite3
import statistics
import time
from pathlib import Path

from agh_cgk.cognitive.decision import Claim, Perspective, decide
from agh_cgk.cognitive.world import Fact, WorldLedger


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "report.json").exists():
        raise RuntimeError("preserve first run")
    path = root / "world.sqlite"
    world = WorldLedger(path)
    facts = []
    for i in range(32):
        parent = Fact(f"parent-{i}", "private", f"source-{i}", "status", "work", "ready", f"op-{i}", 1, 1)
        f = Fact(
            f"fact-{i}",
            "private",
            f"item-{i}",
            "status",
            "work",
            "verified",
            f"analysis-{i}",
            2,
            2,
            kind="verified",
            dependencies=(parent.event_id,),
            verifier=f"review-{i}",
            receipt=f"receipt-{i}",
        )
        world.record(parent, authorized=True)
        world.record(f, authorized=True)
        facts.append(f)
    with sqlite3.connect(path) as db:
        db.executemany(
            "INSERT INTO world_facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                (
                    f"extra-{i}",
                    "private",
                    f"unrelated-{i}",
                    "status",
                    "work",
                    "x",
                    f"src-{i}",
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
    measurements = []
    for n in (1, 8, 32):
        a_times, b_times, digests = [], [], []
        for i in range(31):
            selected = [facts[(i + j) % len(facts)] for j in range(n)]
            views = []
            for j in range(0, n, 8):
                chunk = selected[j : j + 8]
                claims = tuple(Claim(f.slot, f.value, (f.event_id,)) for f in chunk)
                views.append(Perspective(f"checked-{j}", "plan" + str(j), claims, 9900 - j * 10, True))
                wrong = (Claim(chunk[0].slot, "wrong", (chunk[0].event_id,)), *claims[1:])
                views.append(Perspective(f"contradicted-{j}", "wrong-plan", wrong, 9999, True))

            def run(indexed, views=tuple(views)):
                start = time.perf_counter_ns()
                r = decide(world, "private", views, effective_ms=4, known_ms=4, authorized=True, indexed=indexed)
                return r, (time.perf_counter_ns() - start) / 1e6

            if i % 2:
                b, bt = run(True)
                a, at = run(False)
            else:
                a, at = run(False)
                b, bt = run(True)
            assert a == b and a["agh_version"]["agh"] and len(a["rejected"]) == len(views) // 2
            assert a["external_action_authorized"] is False
            digests.append(hashlib.sha256(json.dumps(a, sort_keys=True).encode()).hexdigest())
            a_times.append(at)
            b_times.append(bt)
        measurements.append(
            {
                "slots": n,
                "pairs": 31,
                "reference_p50_ms": statistics.median(a_times),
                "indexed_p50_ms": statistics.median(b_times),
                "reference_p95_ms": sorted(a_times)[29],
                "indexed_p95_ms": sorted(b_times)[29],
                "exact": True,
                "digests": digests,
            }
        )
    result = {
        "synthetic_rows": count,
        "actual_agh_arena": True,
        "actual_sqlite": True,
        "measurements": measurements,
        "model_calls": 0,
        "default_changed": False,
    }
    (root / "report.json").write_text(json.dumps(result, indent=2))
    print([{k: v for k, v in row.items() if k != "digests"} for row in measurements])


if __name__ == "__main__":
    main()
