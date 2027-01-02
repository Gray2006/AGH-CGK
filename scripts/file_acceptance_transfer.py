"""Two-process, actual read-only file acceptance learning experiment.

Fixtures are constructed from a run receipt; they are not user projects. Training
and holdout use independent formats and nonoverlapping files. No generated judge.
"""

import argparse
import csv
import hashlib
import json
import sqlite3
import time
from contextlib import closing
from dataclasses import asdict
from pathlib import Path
from zipfile import ZIP_DEFLATED, BadZipFile, ZipFile

from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.learning import (
    Case,
    CheckedCase,
    MethodOutcome,
    assess_predictions,
    freeze_predictions,
    stage_skill_candidate,
)
from agh_cgk.loop import CGKContext
from agh_cgk.runtime.capacity import Capacity

METHODS = ("open-only", "integrity")


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def packed(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def kernel(path):
    return CognitiveKernel(
        path,
        principal="fixture",
        scope="private",
        total_tokens=1000,
        foreground_tokens=100,
        slots=3,
        capacity=Capacity(memory_bytes=100),
        protected=Capacity(),
        module_demands={
            n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience", "training")
        },
    )


def write_file(path, domain, record):
    if domain == "json":
        path.write_bytes(packed(record))
    elif domain == "csv":
        with path.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=tuple(record))
            writer.writeheader()
            writer.writerow(record)
    elif domain == "zip":
        with ZipFile(path, "w", compression=ZIP_DEFLATED) as z:
            z.writestr("report.json", packed(record))
    elif domain == "sqlite":
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("CREATE TABLE report(identifier TEXT, prompt INTEGER, output INTEGER)")
            db.execute("INSERT INTO report VALUES(?,?,?)", tuple(record.values()))
    else:
        raise ValueError(domain)


def open_ok(path, domain):
    """Read the artifact through its actual normal parser and bounded schema."""
    try:
        if domain == "json":
            data = json.loads(path.read_bytes())
            return set(data) == {"identifier", "prompt", "output"} and isinstance(data["prompt"], int)
        if domain == "csv":
            with path.open(newline="", encoding="utf-8") as f:
                rows = list(csv.DictReader(f, strict=True))
            return (
                len(rows) == 1
                and set(rows[0]) == {"identifier", "prompt", "output"}
                and all(rows[0][k].isdigit() for k in ("prompt", "output"))
            )
        if domain == "zip":
            with ZipFile(path) as z:
                return (
                    z.namelist() == ["report.json"]
                    and z.testzip() is None
                    and set(json.loads(z.read("report.json"))) == {"identifier", "prompt", "output"}
                )
        if domain == "sqlite":
            with closing(sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
                return (
                    db.execute("PRAGMA quick_check").fetchone() == ("ok",)
                    and len(db.execute("SELECT identifier,prompt,output FROM report").fetchall()) == 1
                )
    except (OSError, ValueError, TypeError, KeyError, csv.Error, BadZipFile, sqlite3.DatabaseError):
        return False
    return False


def evaluate(method, path, domain, expected_sha):
    valid = open_ok(path, domain)
    if method == "open-only":
        return valid, 0
    if method == "integrity":
        # No check of an authoritative digest when the basic parse already failed.
        return (valid and sha(path.read_bytes()) == expected_sha), int(valid)
    raise ValueError(method)


def prepare(root, receipt_path):
    """Construct the fixtures, with oracle labels fixed by independent construction."""
    if (root / "manifest.json").exists():
        raise RuntimeError("preserve frozen experiment")
    receipt = json.loads(receipt_path.read_text())
    observed = [x["usage"] for x in receipt]
    assert len(observed) >= 12
    fixtures = root / "fixtures"
    fixtures.mkdir(parents=True)
    manifest = []
    for domain, split in (("json", "train"), ("csv", "train"), ("zip", "holdout"), ("sqlite", "holdout")):
        # Independent task IDs and content; every domain has three acceptance
        # situations per policy: correct, structurally valid but changed, corrupt.
        for i, policy in enumerate(("readability", "integrity")):
            for j, variant in enumerate(("exact", "changed", "corrupt", "exact", "changed", "corrupt")):
                cid = f"{domain}-{i}-{j}"
                usage = observed[(i * 6 + j) % len(observed)]
                original = {"identifier": cid, "prompt": usage["prompt_tokens"], "output": usage["completion_tokens"]}
                path = fixtures / cid
                write_file(path, domain, original)
                original_sha = sha(path.read_bytes())
                if variant == "changed":
                    path.unlink()
                    write_file(path, domain, {**original, "output": original["output"] + 137})
                elif variant == "corrupt":
                    # Distinct bytes for each intentionally malformed fixture.
                    path.write_bytes(("invalid file " + cid).encode())
                actual_sha = sha(path.read_bytes())
                if variant == "exact":
                    assert actual_sha == original_sha
                else:
                    assert actual_sha != original_sha
                # The independent answer is defined by the construction and the
                # supplied task contract, not the candidate method's result.
                oracle = variant == "exact" or (variant == "changed" and policy == "readability")
                case = Case(
                    cid,
                    domain,
                    (("contract", policy),),
                    sha(packed({"input": actual_sha, "expected": original_sha, "contract": policy})),
                )
                manifest.append(
                    {
                        "case": asdict(case),
                        "split": split,
                        "variant": variant,
                        "file_sha": actual_sha,
                        "expected_sha": original_sha,
                        "oracle": oracle,
                        "file": cid,
                    }
                )
    (root / "manifest.json").write_bytes(packed(manifest))
    return manifest


def case_of(row):
    c = {**row["case"]}
    c["attributes"] = tuple(tuple(x) for x in c["attributes"])
    return Case(**c)


def check(root, items, split):
    results = []
    traces = []
    for row in items:
        case = case_of(row)
        p = root / "fixtures" / row["file"]
        assert sha(p.read_bytes()) == row["file_sha"]
        values = []
        outcomes = []
        for method in METHODS:
            start = time.perf_counter_ns()
            answer, checks = evaluate(method, p, case.domain, row["expected_sha"])
            elapsed = (time.perf_counter_ns() - start) // 1000
            passed = answer is row["oracle"]
            values.append(
                {"method": method, "accept": answer, "pass": passed, "integrity_checks": checks, "elapsed_us": elapsed}
            )
            outcomes.append(MethodOutcome(method, passed, elapsed))
        assert sha(p.read_bytes()) == row["file_sha"], "checks must be read-only"
        trace = {"case": asdict(case), "oracle": row["oracle"], "methods": values, "split": split}
        receipt = sha(packed(trace))
        results.append(CheckedCase(case, receipt, split, tuple(outcomes)))
        traces.append({**trace, "receipt": receipt})
    return results, traces


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=("train", "holdout"), required=True)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--source-receipts", type=Path)
    args = parser.parse_args()
    root = args.root
    root.mkdir(parents=True, exist_ok=True)
    if args.stage == "train":
        manifest = prepare(root, args.source_receipts)
        k = kernel(root / "training.sqlite")
        checks, traces = check(root, [r for r in manifest if r["split"] == "train"], "train")
        assert len(checks) == 24
        assert k.retain_training(checks, independently_verified=True, authorized=True) == 24
        book = k.fit_training(allowed_attributes=("contract",), authorized=True)
        assert len(book.rules) == 2
        (root / "training-traces.json").write_bytes(packed(traces))
        (root / "rulebook.json").write_bytes(packed(asdict(book)))
        print("training complete", book.training_digest)
        return
    if (root / "frozen-predictions.json").exists():
        raise RuntimeError("preserve prior heldout run")
    manifest = json.loads((root / "manifest.json").read_bytes())
    items = [r for r in manifest if r["split"] == "holdout"]
    k = kernel(root / "training.sqlite")
    book = k.fit_training(allowed_attributes=("contract",), authorized=True)
    assert packed(asdict(book)) == (root / "rulebook.json").read_bytes()
    frozen = freeze_predictions(book, tuple(case_of(r) for r in items))
    assert len(frozen.cases) == 24
    (root / "frozen-predictions.json").write_bytes(packed(asdict(frozen)))
    checks, traces = check(root, items, "holdout")
    assessed = assess_predictions(frozen, checks, independently_verified=True)

    def score(method_for):
        correct = false_ready = integrity_checks = 0
        for row, trace in zip(items, traces, strict=True):
            method = method_for(row)
            val = next((v for v in trace["methods"] if v["method"] == method), None)
            if val:
                correct += val["pass"]
                false_ready += val["accept"] and not row["oracle"]
                integrity_checks += val["integrity_checks"]
        return {"correct": correct, "false_ready": false_ready, "full_hash_checks": integrity_checks}

    report = {
        "actual_holdout": len(items),
        "train_count": len(book.training_ids),
        "same_rulebook_after_restart": True,
        "candidate": score(lambda r: book.predict(case_of(r))),
        "always_open": score(lambda _: "open-only"),
        "always_digest": score(lambda _: "integrity"),
        "explicit_strong": score(
            lambda r: "integrity" if dict(case_of(r).attributes)["contract"] == "integrity" else "open-only"
        ),
        "assessment": assessed,
        "model_tokens": 0,
        "production_files": False,
    }
    ctx = CGKContext()
    candidate = stage_skill_candidate(
        ctx.skills,
        book,
        skill_id="file-acceptance",
        version="candidate-1",
        source_question_id="fixture-training",
        authorized=True,
    )
    report["candidate_status"] = candidate.status
    report["active_version"] = ctx.skills._skills["file-acceptance"].active_version
    (root / "holdout-traces.json").write_bytes(packed(traces))
    (root / "report.json").write_bytes(packed(report))
    print(json.dumps({k: v for k, v in report.items() if k != "assessment"}, indent=2))


if __name__ == "__main__":
    main()
