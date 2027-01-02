"""Actual local thread/SQLite queue pressure on synthetic hash tasks, no model."""

import argparse
import hashlib
import json
import statistics
import threading
import time
from pathlib import Path

from agh_cgk.runtime.admission import Request
from agh_cgk.runtime.budget import BudgetLedger
from agh_cgk.runtime.capacity import Capacity, CapacityPool
from agh_cgk.runtime.execution import Receipt
from agh_cgk.runtime.modules import ModuleRegistry
from agh_cgk.runtime.queued import QueuedJob, QueuedScheduler
from agh_cgk.runtime.routing import Route
from agh_cgk.runtime.scheduler import Candidate, Scheduler


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "report.json").exists():
        raise RuntimeError("preserve first run")
    ledger = BudgetLedger(root / "ledger.sqlite", total=1000, foreground=200, slots=4)
    pool = CapacityPool(Capacity(local_slots=4), Capacity(local_slots=1))
    q = QueuedScheduler(Scheduler(ledger, pool, ModuleRegistry(pool)))
    lock = threading.Lock()
    calls = {}
    results = {}
    errors = []
    active = [0, 0]
    deferrals = []
    peak = [0, 0]
    payloads = {}
    expected = {}
    for i in range(240):
        name = f"task-{i:03}"
        background = i % 4 != 0
        payload = hashlib.sha256(name.encode()).digest() * 32768
        payloads[name] = payload
        expected[name] = hashlib.sha256(payload).hexdigest()

        def invoke(_, name=name, background=background):
            with lock:
                assert name not in calls
                calls[name] = time.perf_counter_ns()
                active[0] += 1
                active[1] += int(background)
                for idx in (0, 1):
                    peak[idx] = max(peak[idx], active[idx])
                assert active[0] <= 4 and active[1] <= 3
            try:
                return hashlib.sha256(payloads[name]).hexdigest()
            finally:
                with lock:
                    active[0] -= 1
                    active[1] -= int(background)

        demand = Capacity(local_slots=1)
        c = Candidate(
            Route("local-hash", 0, 0, 1, 10000, True, True),
            demand,
            (),
            invoke,
            lambda _, name=name: Receipt(0, "local-" + name),
        )
        q.submit(QueuedJob(Request(name, demand, 0, 120000, i % 11, background), (c,), 10000, 0))
    start = time.perf_counter_ns()

    def worker():
        try:
            while True:
                now = (time.perf_counter_ns() - start) // 1000000
                r = q.run_next(now_ms=now)
                assert not r["expired"]
                if r["task"] is None:
                    if "deferred" in r:
                        with lock:
                            deferrals.append(r["deferred"])
                    if not q.status()["pending"]:
                        return
                    time.sleep(0.001)
                    continue
                assert r["result"].state == "settled"
                with lock:
                    results[r["task"]] = r["result"].result
        except BaseException as exc:
            with lock:
                errors.append(type(exc).__name__ + ":" + str(exc))

    threads = [threading.Thread(target=worker) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(180)
    if any(t.is_alive() for t in threads) or errors:
        (root / "failure.json").write_text(
            json.dumps({"errors": errors, "results": len(results), "pending": q.status()})
        )
        raise RuntimeError("queue pressure failed; preserved report")
    assert results == expected and len(calls) == 240 and pool.available() == pool.total
    assert ledger.audit() == (0, 0, 0) and not q.status()["pending"] and not q.status()["active"]
    delays = {name: (at - start) / 1e6 for name, at in calls.items()}
    report = {
        "actual_threads": 4,
        "actual_compute_tasks": len(results),
        "foreground": 60,
        "background": 180,
        "highest_concurrent_invocations": peak[0],
        "highest_background_invocations": peak[1],
        "wall_ms": (time.perf_counter_ns() - start) / 1e6,
        "median_wait_ms": statistics.median(delays.values()),
        "max_wait_ms": max(delays.values()),
        "model_calls": 0,
        "synthetic_fixture": True,
        "exact_results": True,
        "duplicates": 0,
        "pre_dispatch_deferrals": len(deferrals),
        "deferral_task_ids": deferrals,
        "all_ledger_settled": all(ledger.read_lease(x).state == "settled" for x in results),
        "scope": "local reservation accounting, not OS or remote preemption",
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
