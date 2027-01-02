"""Multi-process real SQLite pressure; token charges are synthetic fixtures only."""

import argparse
import json
import multiprocessing as mp
import time
from pathlib import Path

from agh_cgk.runtime.budget import BudgetLedger, BudgetUnavailable

TOTAL = 2400
PROTECTED = 800
SLOTS = 5


def worker(path, worker_id, pool, count, out):
    b = BudgetLedger(path, total=TOTAL, foreground=PROTECTED, slots=SLOTS)
    rows = []
    for n in range(count):
        op = f"{pool}-{worker_id}-{n}"
        reserved = 2
        attempts = 0
        while True:
            try:
                b.reserve(op, reserved, pool=pool)
                break
            except BudgetUnavailable:
                snap = b.snapshot()
                remaining = TOTAL - snap["accounted_tokens"]
                background_remaining = TOTAL - PROTECTED - snap["background_tokens"]
                if remaining < reserved or (pool == "background" and background_remaining < reserved):
                    rows.append({"op": op, "state": "funds-denied", "attempts": attempts + 1})
                    break
                attempts += 1
                if attempts >= 100:
                    rows.append({"op": op, "state": "slot-denied", "attempts": attempts})
                    break
                time.sleep(0.001)
        if rows and rows[-1]["op"] == op:
            continue
        b.dispatch(op)
        # Synthetic provider evidence, no external dispatch.
        if n % 17 == 0:
            b.mark_unknown(op)
            state = "unknown"
        else:
            b.settle(op, 1, receipt=f"fixture-{op}")
            state = "settled"
        rows.append({"op": op, "state": state, "attempts": attempts + 1})
    Path(out).write_text(json.dumps(rows))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "report.json").exists():
        raise RuntimeError("preserve prior pressure run")
    path = root / "ledger.sqlite"
    b = BudgetLedger(path, total=TOTAL, foreground=PROTECTED, slots=SLOTS)
    ctx = mp.get_context("spawn")
    workers = []
    jobs = [("foreground", i, 350) for i in range(2)] + [("background", i, 350) for i in range(6)]
    start = time.perf_counter_ns()
    for pool, w, count in jobs:
        output = root / f"{pool}-{w}.json"
        p = ctx.Process(target=worker, args=(path, w, pool, count, output))
        p.start()
        workers.append((p, output, pool))
    rows = []
    for p, output, pool in workers:
        p.join(timeout=180)
        if p.is_alive():
            p.terminate()
            p.join()
            raise RuntimeError("pressure worker timed out; do not replay")
        assert p.exitcode == 0
        rows.extend((pool, r) for r in json.loads(output.read_text()))
    wall = (time.perf_counter_ns() - start) // 1000000
    b = BudgetLedger(path, total=TOTAL, foreground=PROTECTED, slots=SLOTS)
    assert len(rows) == 2800 and len({r["op"] for _, r in rows}) == 2800

    def count(pool, state):
        return sum(p == pool and r["state"] == state for p, r in rows)

    before = b.snapshot()
    expected = sum(2 if r["state"] == "unknown" else 1 if r["state"] == "settled" else 0 for _, r in rows)
    expected_bg = sum(
        2 if r["state"] == "unknown" else 1 if r["state"] == "settled" else 0 for p, r in rows if p == "background"
    )
    assert b.audit() == (expected, expected_bg, 0)
    assert before["background_tokens"] <= TOTAL - PROTECTED
    assert before["accounted_tokens"] <= TOTAL
    unknown = tuple(sorted(r["op"] for _, r in rows if r["state"] == "unknown"))
    assert before["unreconciled"] == unknown
    for op in unknown:
        b.settle(op, 1, receipt=f"fixture-{op}")
    b = BudgetLedger(path, total=TOTAL, foreground=PROTECTED, slots=SLOTS)
    assert b.audit() == (expected - len(unknown), expected_bg - count("background", "unknown"), 0)
    assert b.snapshot()["unreconciled"] == ()
    report = {
        "actual_local_processes": 8,
        "tasks": len(rows),
        "wall_ms": wall,
        "foreground": {s: count("foreground", s) for s in ("settled", "unknown", "funds-denied", "slot-denied")},
        "background": {s: count("background", s) for s in ("settled", "unknown", "funds-denied", "slot-denied")},
        "before": before,
        "after": b.snapshot(),
        "synthetic_token_charges": True,
        "actual_model_calls": 0,
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print({k: v for k, v in report.items() if k not in ("before", "after")})


if __name__ == "__main__":
    main()
