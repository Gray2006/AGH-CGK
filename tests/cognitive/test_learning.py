from dataclasses import replace

import pytest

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


def source():
    answer = []
    for domain in ("notes", "inventory"):
        for n in range(4):
            mode = "first" if n % 2 == 0 else "sorted"
            case = Case(f"{domain}-{n}", domain, (("ordering", mode),), f"sha-{domain}-{n}")
            methods = (MethodOutcome("stable", mode == "first", 20), MethodOutcome("sort", mode == "sorted", 40))
            answer.append(CheckedCase(case, f"receipt-{domain}-{n}", "train", methods))
    return answer


def fit(rows):
    return induce(
        rows,
        allowed_attributes=("ordering",),
        minimum_support=4,
        minimum_domains=2,
        independently_verified=True,
        authorized=True,
    )


def test_induction_new_domain_and_candidate_only():
    book = fit(source())
    c = Case("new", "labels", (("ordering", "first"),), "unseen")
    assert book.predict(c) == "stable"
    f = freeze_predictions(book, (c,))
    obs = CheckedCase(c, "holdout", "holdout", (MethodOutcome("stable", True, 20),))
    out = assess_predictions(f, (obs,), independently_verified=True)
    assert out["passed"] == 1 and not out["policy_changed"]
    ctx = CGKContext()
    candidate = stage_skill_candidate(
        ctx.skills, book, skill_id="learned-test", version="v1", source_question_id="question", authorized=True
    )
    assert candidate.status == "candidate"
    assert ctx.skills._skills["learned-test"].active_version is None


def test_counterexample_or_unknown_blocks_rule():
    rows = source()
    changed = replace(rows[0], outcomes=(MethodOutcome("stable", None, None), MethodOutcome("sort", False, 40)))
    book = fit([changed, *rows[1:]])
    c = Case("new", "labels", (("ordering", "first"),), "unseen")
    assert book.predict(c) is None
    f = freeze_predictions(book, (c,))
    result = assess_predictions(
        f,
        (CheckedCase(c, "new-receipt", "holdout", (MethodOutcome("stable", True, 20),)),),
        independently_verified=True,
    )
    assert result["abstained"] == 1


def test_heldout_fences_and_exact_task_identity():
    rows = source()
    b = fit(rows)
    with pytest.raises(ValueError):
        freeze_predictions(b, (rows[0].case,))
    with pytest.raises(ValueError):
        fit([replace(rows[0], split="holdout"), *rows[1:]])
    c = Case("new", "labels", (("ordering", "first"),), "unseen")
    f = freeze_predictions(b, (c,))
    obs = CheckedCase(c, rows[0].receipt, "holdout", (MethodOutcome("stable", True, 20),))
    with pytest.raises(ValueError):
        assess_predictions(f, (obs,), independently_verified=True)
    with pytest.raises(ValueError):
        assess_predictions(
            f, (replace(obs, receipt="new", case=replace(c, input_digest="changed")),), independently_verified=True
        )
    with pytest.raises(ValueError):
        assess_predictions(f, (), independently_verified=True)
    with pytest.raises(PermissionError):
        assess_predictions(f, (replace(obs, receipt="new"),), independently_verified=False)


def test_guard_novel_value_and_input_leak():
    rows = source()
    rows = [replace(r, case=replace(r.case, attributes=(*r.case.attributes, ("equality", "exact")))) for r in rows]
    book = induce(
        rows,
        allowed_attributes=("ordering",),
        guard_attributes=("equality",),
        independently_verified=True,
        authorized=True,
    )
    c = Case("new", "labels", (("ordering", "first"), ("equality", "fold")), "unseen")
    assert book.predict(c) is None
    with pytest.raises(ValueError):
        freeze_predictions(book, (replace(c, input_digest=rows[0].case.input_digest),))
    frozen = freeze_predictions(book, (c,))
    obs = CheckedCase(c, "holdout", "holdout", (MethodOutcome("stable", True, 20),))
    with pytest.raises(ValueError):
        assess_predictions(replace(frozen, manifest_digest="corrupted"), (obs,), independently_verified=True)
