"""CLI: cost attribution, quality dashboard and HTML audit report from an audit bundle."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from agh_cgk.events.models import CognitiveEvent  # noqa: E402
from agh_cgk.insights import cost_attribution, quality_insights, write_audit_html  # noqa: E402


def _load_events(path: str) -> list[CognitiveEvent]:
    bundle = json.loads(Path(path).read_text(encoding="utf-8"))
    events = []
    for raw in bundle.get("events", []):
        if raw.get("payload") == {"redacted": True}:
            continue
        try:
            events.append(CognitiveEvent.model_validate(raw))
        except Exception:
            continue
    return events


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="cgk-insights")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("cost", "quality", "html"):
        p = sub.add_parser(name)
        p.add_argument("bundle", help="path to an audit bundle JSON")
        p.add_argument("--out", default="")
        p.add_argument("--title", default="AGH-CGK Audit Report")
    args = parser.parse_args(argv)
    if args.command == "html":
        bundle = json.loads(Path(args.bundle).read_text(encoding="utf-8"))
        out = write_audit_html(bundle, args.out or "audit_report.html", title=args.title)
        print(f"html report: {out}")
        return 0
    events = _load_events(args.bundle)
    payload = cost_attribution(events).summary() if args.command == "cost" else quality_insights(events).summary()
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"written: {args.out}")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
