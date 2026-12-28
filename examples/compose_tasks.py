"""Offline pipeline discovery for inventory and telemetry, with fresh paired tests."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.tasks import Task, TaskLedger


def inventory(n):
    # Sum duplicate part counts before applying the reorder threshold.
    rows = (("A", n), ("B", 2), ("A", 11 - n))
    return rows, {"B": 2}


def combine(rows):
    totals = {}
    for name, value in rows:
        totals[name] = totals.get(name, 0) + value
    return tuple(totals.items())


def telemetry(n):
    # Drop missing readings, then convert millivolts to volts.
    return (n, None, 2000), (n / 1000, 2.0)


def experiment(path, goal, cases, operations, baseline, compare):
    ledger = TaskLedger(path)
    project = "lab"
    old = "baseline-v1"

    def evaluate(sample, steps):
        value, expected = cases[sample]
        for step in steps:
            value = operations[step](value)
        return compare(value, expected)

    def original(sample):
        value, expected = cases[sample]
        return compare(baseline(value), expected)

    samples = list(cases)
    for sample in samples[:3]:
        passed = original(sample)
        ledger.record(Task(project, goal, sample), old, passed=passed, problem=None if passed else "mismatch")
    result = ledger.compose(project, goal, old, "mismatch", operations=operations, evaluate=evaluate)
    plan = result.candidate
    if plan is None:
        raise RuntimeError("no candidate")
    states = []
    for start in (3, 7):
        batch = [(s, original(s), evaluate(s, plan.steps)) for s in samples[start : start + 4]]
        states.append(TaskLedger(path).review(project, goal, old, plan.strategy, batch))
        if states[-1] == "rejected":
            break
    return plan.steps, states


def run(path):
    stock = {f"part-{n}": inventory(n) for n in (1, 2)}
    stock["part-control"] = ((("C", 3),), {"C": 3})
    stock.update({f"part-{n}": inventory(n) for n in range(3, 11)})

    def low(rows):
        return tuple((name, value) for name, value in rows if value < 10)

    yield experiment(
        path, "restock", stock, {"sum-v1": combine, "filter-v1": low}, low, lambda rows, want: dict(rows) == want
    )
    readings = {f"sensor-{n}": telemetry(n) for n in (11, 12)}
    readings["sensor-control"] = ((0,), (0,))
    readings.update({f"sensor-{n}": telemetry(n) for n in range(13, 21)})
    yield experiment(
        path,
        "voltage",
        readings,
        {
            "drop-missing-v1": lambda xs: tuple(x for x in xs if x is not None),
            "scale-v1": lambda xs: tuple(None if x is None else x / 1000 for x in xs),
        },
        lambda xs: xs,
        lambda xs, want: xs == want,
    )


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        for outcome in run(Path(root) / "tasks.sqlite"):
            print(outcome)
