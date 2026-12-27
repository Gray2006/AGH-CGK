"""Validate complete aligned JSONL evaluation logs and print cost/quality diagnostics."""

from __future__ import annotations

import argparse
import json

from agh_cgk.insights.dialogue_compare import DialogueRun, compare_runs


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--scope", choices=("same-model", "cross-model", "unverified"), default="unverified")
    parser.add_argument("--max-token-ratio", type=float, default=1.05)
    parser.add_argument("--max-extra-calls", type=int, default=0)
    parser.add_argument("--require-cost", action="store_true", help="exit 2 if cost or literal controls regress")
    args = parser.parse_args()
    result = compare_runs(
        DialogueRun.read(args.baseline),
        DialogueRun.read(args.candidate),
        max_token_ratio=args.max_token_ratio,
        max_extra_calls=args.max_extra_calls,
        comparison_scope=args.scope,
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if args.require_cost and not (result["cost_gate"]["passed"] and result["literal_control_gate"]["passed"]):
        raise SystemExit(2)


if __name__ == "__main__":
    main()
