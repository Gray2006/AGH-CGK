"""Offline sensor conversion, ablation, paired review and simulated input drift."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.composition import Contract
from agh_cgk.tasks import Task, TaskLedger


def run(path):
    scope = ("lab", "mean-voltage", "passthrough-v1")
    db = TaskLedger(path)
    cases = {}

    def add(n):
        sample = f"raw-{n}"
        cases[sample] = (f"{n * 1000},NA,{(n + 2) * 1000}", n + 1)
        return sample

    funcs = {
        "split": lambda s: s.split(","),
        "clean": lambda xs: [float(x) for x in xs if x != "NA"],
        "average": lambda xs: sum(xs) / len(xs),
        "volts": lambda x: x / 1000,
    }

    def evaluate(sample, steps):
        x, want = cases[sample]
        try:
            for step in steps:
                x = funcs[step](x)
        except (TypeError, ValueError, AttributeError):
            return False
        return x == want

    # Baseline handles pre-aggregated volts and simple numeric strings.
    def original(sample):
        x, want = cases[sample]
        try:
            return float(x) == want
        except ValueError:
            return False

    cases["zero"] = ("0", 0)
    for sample in ("zero", add(1), add(2)):
        passed = original(sample)
        db.record(Task(*scope[:2], sample), scope[2], passed=passed, problem=None if passed else "format")
    contracts = {
        name: Contract(frozenset([before]), frozenset([after]))
        for name, before, after in [
            ("volts", "mean-mv", "mean-v"),
            ("average", "numbers", "mean-mv"),
            ("split", "csv", "fields"),
            ("clean", "fields", "numbers"),
        ]
    }
    plan = db.compose(
        *scope,
        "format",
        operations=contracts,
        available=frozenset(["csv"]),
        required=frozenset(["mean-v"]),
        evaluate=evaluate,
    ).candidate
    if plan is None:
        raise RuntimeError("no feasible conversion")
    probes = db.probe_steps(*scope, plan, evaluate)
    pair = (*scope, plan.strategy)
    states = []
    for start in (3, 7):
        batch = []
        for n in range(start, start + 4):
            sample = add(n)
            batch.append((sample, original(sample), evaluate(sample, plan.steps)))
        states.append(db.review(*pair, batch))
    # New devices send pre-aggregated nonzero volts instead of millivolt CSV.
    for n in (12, 13):
        sample = f"device-{n}"
        cases[sample] = (str(n), n)
        db.monitor(
            Task(*scope[:2], sample), *pair[2:], baseline=original(sample), candidate=evaluate(sample, plan.steps)
        )
    return plan.steps, probes, states, TaskLedger(path).performance(*pair)


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        print(run(Path(root) / "tasks.sqlite"))
