"""Compare candidate ledger paths including SQLite transactions, synthetic history."""

import json
import statistics
import subprocess
import sys
import tempfile
import time
import types
from pathlib import Path
from sqlite3 import connect

from agh_cgk.runtime.budget import BudgetLedger


def load_baseline(commit):
    source = subprocess.check_output(["git", "show", f"{commit}:src/agh_cgk/runtime/budget.py"], text=True)
    module = types.ModuleType("prior_budget_ledger")
    sys.modules[module.__name__] = module
    exec(compile(source, "prior_budget.py", "exec"), module.__dict__)
    return module.BudgetLedger


def setup(path, ledger_class, n):
    old = ledger_class(path, total=1000000, foreground=0, slots=5)
    with connect(path) as db:
        db.executemany(
            "INSERT INTO scheduler_leases VALUES(?,? ,?,'settled',?,?)",
            ((f"prior-{i}", "foreground", 1, 1, f"receipt-{i}") for i in range(n)),
        )
    return old


def run():
    prior = load_baseline("44e2bfc57bdf9de25d550ff552c3761874ba6e38")
    results = []
    with tempfile.TemporaryDirectory() as d:
        for n in (0, 1000, 10000, 50000):
            a = setup(Path(d) / f"a{n}", prior, n)
            p = Path(d) / f"b{n}"
            setup(p, prior, n)
            b = BudgetLedger(p, total=1000000, foreground=0, slots=5)
            aa, bb = [], []
            for i in range(60):
                order = ((a, aa), (b, bb)) if i % 2 == 0 else ((b, bb), (a, aa))
                for ledger, samples in order:
                    start = time.perf_counter_ns()
                    ledger.reserve(f"new-{i}", 100)
                    ledger.cancel(f"new-{i}")
                    samples.append((time.perf_counter_ns() - start) / 1e6)
            assert a.snapshot() == b.snapshot()
            assert b.audit() == (n, 0, 0)

            def stat(values):
                return {"p50_ms": round(statistics.median(values), 4), "p95_ms": round(sorted(values)[56], 4)}

            results.append({"historical_leases": n, "prior": stat(aa), "aggregate": stat(bb)})
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    run()
