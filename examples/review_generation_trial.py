"""Review a policy-only synthetic trial against fixed cases; never apply it."""

from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import fields
from pathlib import Path

from agh_cgk.insights.policy_trial import PolicyRun, TrialIdentity, review_trial
from agh_cgk.user_relation.generation import DialogueGenerationPolicy
from dynamic_expression_eval import SESSIONS
from score_expression_acceptance import CASES


def load_run(log: str, manifest: str) -> PolicyRun:
    record = json.loads(Path(manifest).read_text(encoding="utf-8"))
    if not isinstance(record, dict) or set(record) != {"identity", "policy", "log_sha256"}:
        raise ValueError("manifest must specify identity, full policy snapshot and log_sha256")
    path = Path(log)
    if path.stat().st_size > 16_000_000:
        raise ValueError("synthetic log exceeds trial size limit")
    data = path.read_bytes().replace(b"\r\n", b"\n")
    if hashlib.sha256(data).hexdigest() != record["log_sha256"]:
        raise ValueError("log digest does not match host manifest")
    snapshot = record["policy"]
    keys = {field.name for field in fields(DialogueGenerationPolicy)}
    if snapshot is not None and (
        not isinstance(snapshot, dict) or set(snapshot) not in (keys, keys - {"adaptive_limits"})
    ):
        raise ValueError("policy snapshot must be complete or null")
    return PolicyRun(
        TrialIdentity(**record["identity"]),
        DialogueGenerationPolicy(**snapshot) if snapshot is not None else None,
        data.decode("utf-8"),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline")
    parser.add_argument("candidate")
    parser.add_argument("--baseline-manifest", required=True)
    parser.add_argument("--candidate-manifest", required=True)
    parser.add_argument("--sessions", type=int, choices=range(2, len(SESSIONS) + 1), default=len(SESSIONS))
    args = parser.parse_args()
    baseline = load_run(args.baseline, args.baseline_manifest)
    candidate = load_run(args.candidate, args.candidate_manifest)
    expected = [(session, query) for session, queries in enumerate(SESSIONS[: args.sessions], 1) for query in queries]
    for run in (baseline, candidate):
        if [(row["session"], row["query"]) for row in run.parsed().rows] != expected:
            raise ValueError("full declared fixture inputs and sessions must match")
    cases = tuple(case for case in CASES if case.turn <= len(expected))
    report = review_trial(baseline, candidate, cases)
    report["fixture_sessions"] = args.sessions
    report["fixture_total_sessions"] = len(SESSIONS)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
