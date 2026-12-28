"""Offline integration. Install the trusted BoardPhase package separately, then pass its corpus directory."""

import json
import re
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.experiments import Design, shared_effects
from agh_cgk.tasks import Task, TaskLedger

FORMAT = Design((("indent", (0, 2)), ("bullet", ("-", "*")), ("newline", ("lf", "crlf"))))
OPS = {"left-align": lambda line: line.lstrip(" "), "dash": lambda line: re.sub(r"^\* ", "- ", line)}


def variant(text, case):
    sep = "\r\n" if case["newline"] == "crlf" else "\n"
    return sep.join(
        " " * case["indent"] + case["bullet"] + line[1:] if line.startswith("- ") else line
        for line in text.splitlines()
    )


def normalize(text, steps):
    lines = text.splitlines()
    for op in steps:
        lines = [OPS[op](line) for line in lines]
    return "\n".join(lines)


def run(corpus, path, parse):
    files = sorted(corpus.glob("*/material.md"))
    if len(files) != 30:
        raise ValueError("expected 30 materials from the pinned corpus")
    texts = {p.parent.name: p.read_text(encoding="utf-8") for p in files}
    names = list(texts)
    if len(set(texts.values())) != len(names):
        raise ValueError("duplicate materials")
    expected = {name: parse(text) for name, text in texts.items()}
    if any(not x.devices or not x.edges for x in expected.values()):
        raise ValueError("empty device or connection control")
    db = TaskLedger(path)
    project = "boardphase"
    goal = "preserve-structure"
    old = "raw-v1"
    reports = {}

    def check(name, case, steps):
        raw = variant(texts[name], case)
        out = parse(normalize(raw, steps) if steps else raw)
        return out.devices == expected[name].devices and out.edges == expected[name].edges

    for name in names[:6]:
        reports[name] = db.experiment(project, "format", old, name, FORMAT, lambda case, n=name: check(n, case, ()))
    effects = shared_effects(reports)

    # Search on discovery boards only. First board is the unchanged control.
    def evaluate(name, steps):
        cases = list(FORMAT.cases())
        if name == names[0]:
            cases = cases[:1]
        return all(check(name, c, steps) for c in cases)

    for name in names[:6]:
        passed = evaluate(name, ())
        db.record(Task(project, goal, name), old, passed=passed, problem=None if passed else "structure")
    result = db.compose(project, goal, old, "structure", operations=OPS, evaluate=evaluate)
    plan = result.candidate
    if plan is None:
        raise RuntimeError("no preservation strategy")
    pair = (project, goal, old, plan.strategy)
    states = []
    passed = [0, 0]
    for start in (6, 10):
        batch = []
        for name in names[start : start + 4]:
            a, b = evaluate(name, ()), evaluate(name, plan.steps)
            batch.append((name, a, b))
            passed[0] += a
            passed[1] += b
        state = TaskLedger(path).review(*pair, batch)
        states.append(state)
        if state == "rejected":
            raise RuntimeError("review rejected")
    monitored = 0
    for name in names[14:]:
        a, b = evaluate(name, ()), evaluate(name, plan.steps)
        monitored += b
        if db.monitor(Task(project, goal, name), old, plan.strategy, baseline=a, candidate=b) == old:
            raise RuntimeError("retired")
    return {
        "boards": len(names),
        "devices": sum(len(x.devices) for x in expected.values()),
        "edges": sum(len(x.edges) for x in expected.values()),
        "effects": effects,
        "steps": plan.steps,
        "review": states,
        "review_passed": passed,
        "monitor_passed": monitored,
    }


if __name__ == "__main__":
    from boardphase.workers import parse

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as root:
        print(json.dumps(run(args.corpus, Path(root) / "lab.sqlite", parse), ensure_ascii=False))
