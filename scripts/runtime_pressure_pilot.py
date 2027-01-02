"""Actual local operations under advertised resource pressure, no model calls."""

import argparse
import hashlib
import json
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from agh_cgk.runtime.budget import BudgetLedger, BudgetUnavailable
from agh_cgk.runtime.capacity import Capacity, CapacityPool
from agh_cgk.runtime.execution import Receipt
from agh_cgk.runtime.modules import ModuleRegistry
from agh_cgk.runtime.routing import Route
from agh_cgk.runtime.scheduler import Candidate, Scheduler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--direct-only", action="store_true")
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "report.json").exists():
        raise RuntimeError("preserve prior actual pressure trial")
    # Capacity units are explicit host reservations, not OS RSS enforcement.
    actual_count = 384

    def run(label, fallback, forced_light=False):
        ledger = BudgetLedger(root / (label + ".sqlite"), total=1000, foreground=200, slots=4)
        pool = CapacityPool(Capacity(memory_bytes=100, local_slots=4), Capacity(memory_bytes=25, local_slots=1))
        reg = ModuleRegistry(pool)
        sch = Scheduler(ledger, pool, reg)
        pool.acquire("background-reservation", Capacity(memory_bytes=70, local_slots=1), background=True)

        def job(i):
            payload = f"local-report-{i}\n".encode() * 2048
            expected = hashlib.sha256(payload).hexdigest()
            called = []

            def heavy(_):
                called.append("heavy")
                return hashlib.sha256(payload).hexdigest()

            def light(_):
                called.append("light")
                digest = hashlib.sha256()
                for offset in range(0, len(payload), 1024):
                    digest.update(payload[offset : offset + 1024])
                return digest.hexdigest()

            routes = (
                Candidate(
                    Route("heavy", 0, 0, 1, 10000, True, True),
                    Capacity(memory_bytes=60, local_slots=1),
                    (),
                    heavy,
                    lambda _: Receipt(0, f"heavy-{i}"),
                ),
                Candidate(
                    Route("light", 0, 0, 2, 10000, True, True),
                    Capacity(memory_bytes=10, local_slots=1),
                    (),
                    light,
                    lambda _: Receipt(0, f"light-{i}"),
                ),
            )
            start = time.perf_counter_ns()
            try:
                result = sch.run(
                    f"op-{i}",
                    routes[1:] if forced_light else routes,
                    quality=10000,
                    budget=0,
                    deadline_ms=1000,
                    allow_capacity_fallback=fallback,
                )
                output = result.result
                route = result.route
                state = result.state
            except BudgetUnavailable:
                output, route, state = None, None, "capacity_unavailable"
            return {
                "id": i,
                "state": state,
                "route": route,
                "correct": output == expected,
                "called": called,
                "elapsed_us": (time.perf_counter_ns() - start) // 1000,
            }

        begin = time.perf_counter_ns()
        with ThreadPoolExecutor(max_workers=3) as executor:
            rows = list(executor.map(job, range(actual_count)))
        wall_ms = (time.perf_counter_ns() - begin) // 1000000
        assert pool.available() == Capacity(memory_bytes=30, local_slots=3)
        pool.release("background-reservation")
        assert pool.available() == pool.total
        assert ledger.audit() == (0, 0, 0)
        assert ledger.snapshot()["unreconciled"] == ()
        assert all(len(r["called"]) <= 1 for r in rows)
        (root / (label + "-rows.json")).write_text(json.dumps(rows, indent=2))
        return {
            "tasks": len(rows),
            "verified": sum(r["correct"] for r in rows),
            "capacity_denied": sum(r["state"] == "capacity_unavailable" for r in rows),
            "actual_calls": sum(len(r["called"]) for r in rows),
            "wall_ms": wall_ms,
            "p95_us": sorted(r["elapsed_us"] for r in rows)[(len(rows) * 95 + 99) // 100 - 1],
            "model_tokens": 0,
            "full_accounting_verified": True,
        }

    report = {"admission_only": True, "os_resource_enforcement": False, "profit_or_general_quality_claim": False}
    if args.direct_only:
        report["direct_eligible"] = run("direct", False, True)
    else:
        report["baseline_no_fallback"] = run("baseline", False)
        report["opt_in_fallback"] = run("fallback", True)
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
