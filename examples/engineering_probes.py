"""Probe real validation functions with generated strings. No network or user data."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.retrieval.real_sources.catalog_feed import PublicCorpusRetriever
from agh_cgk.tasks import Fact, Task, TaskLedger


def run(root, transfer=True):
    ledger = TaskLedger(root / "experiments.sqlite")
    feed = root / "probe.jsonl"
    reader = PublicCorpusRetriever(files=(feed,))

    def claim(text):
        row = {"topic": "test", "uri": "mock://probe", "content": "fixture", "license": "synthetic", "claim": text}
        feed.write_text(json.dumps(row) + "\n", encoding="utf-8")
        try:
            return bool(reader.search("test"))
        except ValueError as exc:
            if str(exc) != "oversized matching research row":
                raise
            return False

    def field(text, constructor):
        try:
            constructor(text)
        except ValueError as exc:
            if "trimmed fields" not in str(exc):
                raise
            return False
        return True

    checks = {
        "task": lambda text: field(text, lambda x: Task("p", "g", x)),
        "fact": lambda text: field(text, lambda x: Fact("spec", "part", x, "fixture", 1)),
        "claim": claim,
    }
    groups = {
        "validation": frozenset(["storage", "retrieval"]),
        "storage": frozenset(["task", "fact"]),
        "retrieval": frozenset(["claim"]),
    }
    targets = frozenset(["validation"])
    project = "fixture"
    strategy = "accept-v1"
    results = {}
    for _ in range(48):
        trial = ledger.next_experiment(
            project, strategy, targets=targets, groups=groups, low=1, high=1024, transfer=transfer
        )
        if trial is None:
            break
        goal = trial.goal
        ok = checks[goal]("x" * trial.value)
        ledger.record(Task(project, goal, trial.sample), strategy, passed=ok, problem=None if ok else "rejected")
        results.setdefault(goal, []).append((trial.value, trial.reason, ok))
    if not all(ledger.boundaries(project, key, strategy) for key in checks):
        raise RuntimeError("incomplete coverage")
    return {key: (ledger.boundaries(project, key, strategy), len(rows)) for key, rows in results.items()}


if __name__ == "__main__":
    for enabled in (False, True):
        with TemporaryDirectory() as directory:
            print("Transfer", enabled, run(Path(directory), enabled))
