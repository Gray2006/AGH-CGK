"""Transfer numeric ordering to release pairs from the repository changelog."""

import re
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.tasks import Task, TaskLedger


def run(path):
    log = TaskLedger(path)
    for n in range(2, 6):
        strategy = "lexical" if n < 4 else "numeric"
        values = [str(n), str(n * 10 - 1)]
        passed = sorted(values, key=int if strategy == "numeric" else str) == values
        log.record(Task("repo", "integer", f"int-{n}"), strategy, passed=passed, problem=None if passed else "order")
    old, new, problem = log.propose("repo", "integer")
    for start in (6, 21):
        batch = []
        for n in range(start, start + 4):
            values = [str(n), str(n * 10 - 1)]
            batch.append((f"int-{n}", sorted(values) == values, sorted(values, key=int) == values))
        log.review("repo", "integer", old, new, batch)

    # Freeze the period and use the changelog's newest-first order as oracle.
    text = (Path(__file__).resolve().parents[1] / "CHANGELOG.md").read_text(encoding="utf-8")
    releases = re.findall(r"^## (0\.\d+\.\d+) \(\d{4}-", text, re.M)
    releases = releases[releases.index("0.17.0") :]
    pairs = list(zip(releases[:10], releases[-10:], strict=True))
    for high, low in pairs[:2]:
        passed = high > low
        log.record(Task("repo", "version", high), old, passed=passed, problem=None if passed else problem)
    suggestion = log.propose_transfer("repo", "version", old, problem, allowed={"numeric"})
    assert suggestion == ("lexical", "numeric", "order", "integer")
    print("Proposal", suggestion)

    def numeric(version):
        return tuple(map(int, version.split(".")))

    outcomes = []
    for start in (2, 6):
        batch = [(hi, hi > lo, numeric(hi) > numeric(lo)) for hi, lo in pairs[start : start + 4]]
        state = TaskLedger(path).review("repo", "version", old, suggestion[1], batch)
        outcomes.append((state, sum(a for _, a, b in batch), sum(b for _, a, b in batch)))
    return outcomes


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        print("State, baseline passes, candidate passes", run(Path(root) / "tasks.sqlite"))
