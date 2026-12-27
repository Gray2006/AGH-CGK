"""Reuse an editorial workflow in software delivery, then simulate losing one prerequisite."""

from agh_cgk.reasoning import SymbolicRule, compare_interventions, review_transfer


def main():
    workflow = [
        SymbolicRule("check", ("edited", "approved"), "printable"),
        SymbolicRule("publish", ("printable", "scheduled"), "published"),
    ]
    alignment = {
        "edited": "built",
        "approved": "tested",
        "printable": "deployable",
        "scheduled": "window",
        "published": "deployed",
    }
    cases = [
        ({"built", "tested", "window"}, True),
        ({"built", "tested"}, False),
        ({"built", "window"}, False),
        ({"tested", "window"}, False),
    ]
    review = review_transfer(workflow, alignment, "deployed", cases)
    if not review.rules:
        raise ValueError(f"Target validation failed: {review.failed_cases}, {review.untested_rules}")
    for prerequisite in ("tested", "window"):
        print(prerequisite, compare_interventions(review.rules, cases[0][0], {prerequisite: False}))


if __name__ == "__main__":
    main()
