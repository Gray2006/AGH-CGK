"""Compare a shared text-import strategy on real artifacts with generated quotation prefixes."""

import ast
import json
from argparse import ArgumentParser
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.adapters.frameworks import FrameworkRun, ToolSpec, build_governed_tools
from agh_cgk.loop import CGKContext
from agh_cgk.retrieval.real_sources.catalog_feed import PublicCorpusRetriever
from agh_cgk.tasks import Task, TaskLedger

ROOT = Path(__file__).resolve().parents[1]
RAW = "raw-v1"
UNQUOTE = "remove-one-quote-v1"


def run(root, corpus, parse):
    db = TaskLedger(root / "ledger.sqlite")
    run = FrameworkRun(CGKContext(), "langgraph")
    project = "import"

    def board(text):
        content = parse(text)
        return content.devices, content.edges

    def program(text):
        try:
            return ast.dump(ast.parse(text))
        except SyntaxError:
            return None

    def research(text):
        path = root / "public.jsonl"
        path.write_text(text, encoding="utf-8")
        try:
            return [(r.content, r.claim) for r in PublicCorpusRetriever(files=(path,)).search("cgk")]
        except json.JSONDecodeError:
            return None

    def feed(path):
        lines = path.read_text(encoding="utf-8").splitlines()
        return json.dumps(
            {
                "topic": "cgk",
                "uri": path.as_uri(),
                "content": "\n".join(lines)[:3000],
                "claim": lines[0][:250],
                "license": "MIT",
            },
            ensure_ascii=False,
        )

    corpora = {
        "board": (board, [p.read_text(encoding="utf-8") for p in sorted(corpus.glob("*/material.md"))[:12]]),
        "python": (
            program,
            [
                p.read_text(encoding="utf-8")
                for p in sorted((ROOT / "src/agh_cgk").glob("*.py"))
                if p.stat().st_size > 100
            ][:10],
        ),
        "research": (research, [feed(p) for p in sorted((ROOT / "docs").glob("*.md"))[:10]]),
    }
    results = {}
    for goal, (reader, inputs) in corpora.items():
        expected = [reader(text) for text in inputs]
        if len(set(inputs)) != len(inputs) or len(inputs) != (12 if goal == "board" else 10) or not all(expected):
            raise ValueError("incomplete or duplicate fixtures")

        def process(index, strategy, inputs=inputs, reader=reader):
            lines = ["> " + line for line in inputs[index].splitlines()]
            if strategy == UNQUOTE:
                lines = [line.removeprefix("> ") for line in lines]
            return reader("\n".join(lines))

        def check(index, value, expected=expected):
            return value == expected[index]

        for i in range(len(inputs) - 8):
            strategy = RAW if i < 2 else UNQUOTE
            db.execute(
                Task(project, goal, f"{goal}-{i}"),
                strategy,
                run=run,
                operation=ToolSpec("parse_input", lambda i=i, s=strategy: process(i, s), estimate_tokens=1),
                verifier=ToolSpec("compare", lambda value, i=i: check(i, value), estimate_tokens=1),
                problem="quoted_input",
            )
        if goal == "board":
            proposal = db.propose(project, goal)
        else:
            proposal = db.propose_transfer(project, goal, RAW, "quoted_input", allowed={UNQUOTE})
        if not proposal:
            raise RuntimeError(f"no proposal for {goal}")
        tools = build_governed_tools(
            run, [ToolSpec("parse_input", process, estimate_tokens=1), ToolSpec("compare", check, estimate_tokens=1)]
        )

        def passed(index, strategy, tools=tools):
            return tools["compare"](index, tools["parse_input"](index, strategy))

        pairs = []
        for i in range(len(inputs) - 8, len(inputs)):
            pairs.append((f"{goal}-{i}", passed(i, RAW), passed(i, proposal[1])))
        states = []
        for batch in (pairs[:4], pairs[4:]):
            state = db.review(project, goal, RAW, proposal[1], batch)
            states.append(state)
            if state == "rejected":
                break
        results[goal] = {
            "source": proposal[3] if len(proposal) > 3 else "local",
            "states": states,
            "baseline": sum(a for _, a, b in pairs),
            "candidate": sum(b for _, a, b in pairs),
        }
    results["calls"] = sum(e.event_type == "tool.called" for e in run.ctx.store.events)
    return results


if __name__ == "__main__":
    from boardphase.workers import parse

    parser = ArgumentParser(description=__doc__)
    parser.add_argument("corpus", type=Path)
    with TemporaryDirectory() as d:
        print(json.dumps(run(Path(d), parser.parse_args().corpus, parse)))
