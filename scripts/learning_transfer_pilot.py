"""Predeclared deterministic technique-learning experiment, not general intelligence."""

import argparse
import hashlib
import json
import random
import time
from dataclasses import asdict
from pathlib import Path

from agh_cgk.cognitive.learning import (
    Case,
    CheckedCase,
    MethodOutcome,
    assess_predictions,
    freeze_predictions,
    induce,
    stage_skill_candidate,
)
from agh_cgk.loop import CGKContext


def sha(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def execute(method, values):
    if method == "stable-exact":
        return list(dict.fromkeys(values))
    if method == "sort-exact":
        return sorted(set(values))
    kept = {}
    for v in values:
        kept.setdefault(v.casefold(), v)
    if method == "stable-fold":
        return list(kept.values())
    if method == "sort-fold":
        return [kept[k] for k in sorted(kept)]
    raise ValueError("unknown method")


METHODS = ("stable-exact", "sort-exact", "stable-fold", "sort-fold")


def oracle(values, ordering, equality):
    """Separately implemented direct reference, no strategy learner."""
    seen = []
    out = []
    for v in values:
        key = v if equality == "exact" else v.casefold()
        if key not in seen:
            seen.append(key)
            out.append((key, v))
    if ordering == "sort":
        # explicit insertion order instead of candidate sorting implementation
        ordered = []
        for pair in out:
            i = 0
            while i < len(ordered) and ordered[i][0] < pair[0]:
                i += 1
            ordered.insert(i, pair)
        out = ordered
    return [v for _, v in out]


def create_set(seed, domains, fold, each):
    rng = random.Random(seed)
    result = []
    for domain in domains:
        for i in range(each):
            ordering = ("stable", "sort")[i % 2]
            equality = ("exact", "fold")[(i // 2) % 2] if fold else "exact"
            values = ["b", "A", "a", "C", "B", "c", *rng.choices(["D", "d", "e", "E", "a", "B"], k=12)]
            rng.shuffle(values)
            # Domain identity differs; all data are fictional.
            values = [domain + "-" + v for v in values]
            case = Case(f"{domain}-{i}", domain, (("ordering", ordering), ("equality", equality)), sha(values))
            result.append((case, values))
    return result


def check(items, split):
    rows = []
    raw = []
    for case, values in items:
        facts = dict(case.attributes)
        expected = oracle(values, facts["ordering"], facts["equality"])
        results = []
        receipt_rows = []
        for method in METHODS:
            start = time.perf_counter_ns()
            answer = execute(method, values)
            elapsed = (time.perf_counter_ns() - start) // 1000
            passed = answer == expected
            results.append(MethodOutcome(method, passed, elapsed))
            receipt_rows.append({"strategy": method, "actual": answer, "passed": passed, "elapsed_us": elapsed})
        payload = {"case": asdict(case), "reference": expected, "actual": receipt_rows, "split": split}
        receipt = sha(payload)
        rows.append(CheckedCase(case, receipt, split, tuple(results)))
        raw.append({**payload, "verified_receipt": receipt})
    return rows, raw


def fit(rows, *, guards=(), attrs=("ordering",), max_conditions=1):
    return induce(
        rows,
        allowed_attributes=attrs,
        guard_attributes=guards,
        max_conditions=max_conditions,
        independently_verified=True,
        authorized=True,
        minimum_support=4,
        minimum_domains=2,
    )


def compare_fixed(rows, method):
    return sum(next(r for r in row.outcomes if r.method == method).passed for row in rows)


def compare_strong(rows):
    return sum(
        next(
            r
            for r in row.outcomes
            if r.method == dict(row.case.attributes)["ordering"] + "-" + dict(row.case.attributes)["equality"]
        ).passed
        for row in rows
    )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    train1 = create_set(3101, ("inventory", "reading"), False, 8)
    held1 = create_set(9101, ("recipe", "labels"), True, 12)
    calibrate = create_set(5101, ("warehouse", "notes"), True, 12)
    held2 = create_set(9102, ("playlist", "catalog"), True, 12)
    raw_manifest = {
        name: [{"case": asdict(c), "values": v} for c, v in rows]
        for name, rows in (
            ("source_training", train1),
            ("holdout_1", held1),
            ("new_calibration", calibrate),
            ("holdout_2", held2),
        )
    }
    # Persist all four partitions before the first measurement.
    (args.output / "frozen_manifest.json").write_text(json.dumps(raw_manifest, ensure_ascii=False, indent=2))
    a, ar = check(train1, "train")
    control = fit(a)
    guarded = fit(a, guards=("equality",))
    h1 = [c for c, _ in held1]
    f1 = freeze_predictions(control, h1)
    g1 = freeze_predictions(guarded, h1)
    (args.output / "holdout1-predictions.json").write_text(
        json.dumps([asdict(f1), asdict(g1)], ensure_ascii=False, indent=2)
    )
    # Only now run holdout 1.
    hb, hbr = check(held1, "holdout")
    old_un = assess_predictions(f1, hb, independently_verified=True)
    old_guard = assess_predictions(g1, hb, independently_verified=True)
    # Correction uses different, predeclared actual calibration samples, never holdout outcomes.
    c, cr = check(calibrate, "train")
    revised = fit([*a, *c], guards=("equality",), attrs=("ordering", "equality"), max_conditions=2)
    h2 = [x for x, _ in held2]
    f2 = freeze_predictions(revised, h2)
    prerevision = freeze_predictions(guarded, h2)
    (args.output / "holdout2-predictions.json").write_text(
        json.dumps([asdict(f2), asdict(prerevision)], ensure_ascii=False, indent=2)
    )
    hc, hcr = check(held2, "holdout")
    revised_result = assess_predictions(f2, hc, independently_verified=True)
    before_result = assess_predictions(prerevision, hc, independently_verified=True)
    stable = max(METHODS, key=lambda m: (compare_fixed([*a, *c], m), m))
    ctx = CGKContext()
    skill = stage_skill_candidate(
        ctx.skills,
        revised,
        skill_id="unique-order-study",
        version="1",
        source_question_id="predeclared-fixture",
        authorized=True,
    )
    report = {
        "manifest_digest": sha(raw_manifest),
        "source_training": len(a),
        "new_calibration": len(c),
        "holdout_1": {
            "samples": len(hb),
            "unguarded_negative_control": old_un,
            "guarded": old_guard,
            "strong_explicit": compare_strong(hb),
        },
        "holdout_2": {
            "samples": len(hc),
            "before_replay": before_result,
            "revised": revised_result,
            "best_fixed_training_method": stable,
            "fixed": compare_fixed(hc, stable),
            "strong_explicit": compare_strong(hc),
            "no_transfer_known_domain": 0,
        },
        "skill_candidate_status": skill.status,
        "active": ctx.skills._skills["unique-order-study"].active_version,
        "policy_changed": False,
        "model_calls": 0,
    }
    (args.output / "raw-receipts.json").write_text(json.dumps([*ar, *hbr, *cr, *hcr], ensure_ascii=False, indent=2))
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2))
    for k in ("holdout_1", "holdout_2"):
        print(
            k,
            {
                n: {x: v for x, v in row.items() if x != "rows"} if isinstance(row, dict) else row
                for n, row in report[k].items()
            },
        )
    print("candidate", skill.status, "active", report["active"])


if __name__ == "__main__":
    main()
