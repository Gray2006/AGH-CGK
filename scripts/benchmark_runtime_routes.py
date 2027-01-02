"""Reproducible synthetic ranking benchmark including ctypes conversion."""

import argparse
import json
import random
import statistics
import time
from pathlib import Path

from agh_cgk.runtime.native import NativeRouter
from agh_cgk.runtime.routing import Route, choose_route


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("native", type=Path)
    args = parser.parse_args()
    native = NativeRouter(args.native)
    if not native.available:
        raise RuntimeError("native build required")
    rnd = random.Random(8102)
    result = []
    for n in (4, 32, 256, 4096):
        rows = [
            Route(str(i), 1, rnd.randrange(100), rnd.randrange(100), rnd.randrange(10001), True, True) for i in range(n)
        ]
        opts = {"minimum_quality": 5000, "budget": 60, "deadline_ms": 80}
        assert native.choose(rows, **opts) == choose_route(rows, **opts)
        a, b = [], []
        for i in range(200):
            for fn, series in (
                ((choose_route, a), (native.choose, b)) if i % 2 == 0 else ((native.choose, b), (choose_route, a))
            ):
                start = time.perf_counter_ns()
                fn(rows, **opts)
                series.append((time.perf_counter_ns() - start) / 1000)

        def stat(samples):
            return {"p50_us": round(statistics.median(samples), 3), "p95_us": round(sorted(samples)[189], 3)}

        result.append({"rows": n, "python": stat(a), "rust_bridge": stat(b)})
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
