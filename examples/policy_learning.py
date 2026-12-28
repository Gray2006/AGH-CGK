"""Select a policy before seeing each paired suite. Use separate projects per run."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.tasks import TaskLedger
from transfer_benchmark import cost, held_out


def run(path):
    db = TaskLedger(path)
    costs = {}
    for i, suites in enumerate(held_out()):
        for family, limits in zip(("distinct", "shared", "mixed"), suites, strict=True):
            choice = db.policy("lab", family)["transfer"]
            modes = (False, True, "adaptive")
            observed = [cost(limits, mode) for mode in modes]
            selected = observed[modes.index(choice)]
            totals = costs.setdefault(family, [0, 0, 0, 0])
            costs[family] = [x + y for x, y in zip(totals, [*observed, selected], strict=True)]
            db.record_costs(
                "lab", family, f"{family}-{i}", independent=observed[0], fixed=observed[1], adaptive=observed[2]
            )
    return costs


if __name__ == "__main__":
    with TemporaryDirectory() as directory:
        print("independent, fixed, adaptive, preselected", run(Path(directory) / "costs.sqlite"))
