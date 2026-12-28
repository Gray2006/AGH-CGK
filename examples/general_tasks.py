"""Three deterministic, synthetic tasks. No provider, model or credentials."""

from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.adapters.retrieval import RetrievalResult
from agh_cgk.cognition import research_quality
from agh_cgk.tasks import Fact, Task, TaskLedger


def run(path):
    log = TaskLedger(path)
    # A design revision changes the comparison, while historical replay stays stable.
    for t, v in enumerate(("12", "5")):
        log.remember("board", Fact("supply", "expected_V", v, f"spec-{t}", t))
    checks = [int(log.recall("board", "supply", "expected_V", as_of=t).value) == 5 for t in range(2)]
    assert checks == [False, True]
    print("Board specification match before/after", checks)

    rows = [
        RetrievalResult("mock://manual/a", "mock-local", "A describes a queue", "FIFO"),
        RetrievalResult("mock://manual/b", "mock-local", "B illustrates a queue", "FIFO"),
    ]
    first = research_quality(rows)["verdict"]
    rows.append(RetrievalResult("mock://reference/c", "mock-local", "C gives an ordering example", "FIFO"))
    second = research_quality(rows)["verdict"]
    assert (first, second) == ("single_origin", "diverse")
    print("Research source check", first, second)

    def compare(n):
        # Different digit counts cause lexical sorting to misorder version components.
        values = [str(n * 10 - 1), str(n)]
        expected = [str(n), str(n * 10 - 1)]
        return str(n), sorted(values) == expected, sorted(values, key=int) == expected

    for n in range(2, 6):
        sample, old, new = compare(n)
        passed = old if n < 4 else new
        log.record(
            Task("code", "sort", sample),
            "lexical" if n < 4 else "numeric",
            passed=passed,
            problem=None if passed else "order",
        )
    proposal = log.propose("code", "sort")
    assert proposal == ("lexical", "numeric", "order")
    for start in (6, 21):
        result = TaskLedger(path).review("code", "sort", *proposal[:2], [compare(n) for n in range(start, start + 4)])
        print("Sort review", result)
    assert result == "eligible"


if __name__ == "__main__":
    with TemporaryDirectory() as root:
        run(Path(root) / "tasks.sqlite")
