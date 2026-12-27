"""Run the opt-in cognitive loop locally; no external user messaging by default."""

from __future__ import annotations

import argparse
import json
import signal
import threading
from pathlib import Path

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.background import SkillStore
from agh_cgk.cognition import AutonomyPolicy, CognitiveKernel, CognitiveStore, ResearchTopic
from agh_cgk.loop import CGKContext
from agh_cgk.retrieval.real_sources.catalog_feed import PublicCorpusRetriever

BASE = Path(__file__).parent
CATALOG = (
    ResearchTopic("architecture", "认知架构", priority=0.9),
    ResearchTopic("curiosity", "内在动机", requires=("architecture",)),
    ResearchTopic("affect", "情绪评价", requires=("architecture",)),
    ResearchTopic("initiative", "主动交互", requires=("architecture",)),
)


def make_kernel(directory, *, url=None, policy=None, send=None):
    directory = Path(directory)
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    checks = json.loads((BASE / "cognitive_checks.json").read_text(encoding="utf-8"))

    def replay(candidate):
        required = checks.get(candidate.skill_id.removeprefix("skill:"), [])
        return bool(required) and all(t in candidate.artifact for t in required)

    def contract(candidate):
        topic = candidate.skill_id.removeprefix("skill:")
        return topic in checks and topic in candidate.artifact and 4 <= len(candidate.artifact) <= 600

    retriever = (
        PublicCorpusRetriever(urls=(url,)) if url else PublicCorpusRetriever(files=(BASE / "cognitive_topics.jsonl",))
    )
    return CognitiveKernel(
        CognitiveStore(directory / "cognition.sqlite"),
        SkillStore(directory / "skills.sqlite"),
        CATALOG,
        retriever,
        replay=replay,
        contract=contract,
        policy=policy or AutonomyPolicy(enabled=True),
        send=send,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("state_dir")
    parser.add_argument("--once", action="store_true", help="execute one bounded cognitive cycle then stop")
    parser.add_argument("--poll", type=float, default=60)
    parser.add_argument("--feed-url", help="explicit HTTPS JSONL feed (no arbitrary crawling)")
    parser.add_argument(
        "--require-source-diversity",
        action="store_true",
        help="require distinct origins and distinct supporting texts for each new learning cycle",
    )
    parser.add_argument("--pause", action="store_true")
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    if args.pause and args.resume:
        parser.error("--pause and --resume are mutually exclusive")
    kernel = make_kernel(
        args.state_dir,
        url=args.feed_url,
        policy=AutonomyPolicy(enabled=True, require_source_diversity=args.require_source_diversity),
    )
    if args.pause or args.resume:
        kernel.pause(args.pause)
        print(json.dumps({"paused": args.pause}))
        return

    def new_context():
        return CGKContext(budget=BudgetVector(compute_units=1000, wall_ms=60000, usd=10))

    ctx = new_context()
    if args.once:
        print(json.dumps(kernel.tick(ctx), ensure_ascii=False))
        return
    stop = threading.Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, lambda *_: stop.set())
    kernel.run(ctx, stop, poll_seconds=args.poll, renew_context=new_context)


if __name__ == "__main__":
    main()
