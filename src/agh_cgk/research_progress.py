"""Bounded goal history and pre-outcome forecasts for autonomous research."""

from collections import Counter

WINDOW = 16
# A review that returns the same result is useful, but it is not a promotion.
_EVALUATED = {"promoted", "unchanged", "rejected", "no evidence", "unresolved evidence"}


def remember(topics, action, at, status, quality):
    goal = topics.setdefault(action["goal"], {})
    record = goal.setdefault("journey", {"started": at, "attempts": 0, "rows": []})
    record["attempts"] += 1
    record["rows"].append(
        {
            "at": at,
            "topic": action["topic"],
            "phase": action["phase"],
            "prediction": action["promotion_forecast"],
            "status": status,
            "verdict": quality.get("verdict", "not_evaluated"),
        }
    )
    del record["rows"][:-WINDOW]


def observations(topics, catalog):
    return [
        row
        for key in catalog
        for row in topics.get(key, {}).get("journey", {}).get("rows", ())
        if row["topic"] in catalog and row["status"] in _EVALUATED
    ]


def forecast(rows, topic, phase):
    """Borrow a smoothed prior from other topics, then update with this topic's experience."""
    peers = [r for r in rows if r["phase"] == phase and r["topic"] != topic]
    own = [r for r in rows if r["phase"] == phase and r["topic"] == topic]
    prior = (1 + sum(r["status"] == "promoted" for r in peers)) / (2 + len(peers))
    prior = max(0.25, min(0.75, prior))
    estimate = (4 * prior + sum(r["status"] == "promoted" for r in own)) / (4 + len(own))
    # A bounded response to out-of-sample errors. Do not turn an early streak into certainty.
    samples = len(own) + len(peers)
    if samples >= 4:
        bias = sum(r["prediction"] - int(r["status"] == "promoted") for r in rows if r["phase"] == phase) / samples
        estimate -= max(-0.1, min(0.1, bias / 4))
    return round(max(0.02, min(0.98, estimate)), 4)


def summarize(rows):
    if not rows:
        return {
            "samples": 0,
            "promotions": 0,
            "brier": None,
            "bias": None,
            "signal": "insufficient",
            "recurring_issue": None,
        }
    errors = [r["prediction"] - int(r["status"] == "promoted") for r in rows]
    # Goal histories are grouped by catalog, not chronological. Only retire
    # earlier failures of the same topic and phase after independent success.
    recovered = {}
    for row in rows:
        if "at" in row and row["status"] == "promoted" and row["verdict"] == "diverse":
            key = (row["topic"], row["phase"])
            recovered[key] = max(row["at"], recovered.get(key, row["at"]))
    unresolved = [
        row for row in rows if "at" not in row or row["at"] >= recovered.get((row["topic"], row["phase"]), row["at"])
    ]
    issues = Counter(
        r["verdict"]
        for r in unresolved
        if r["status"] != "promoted" and r["verdict"] not in ("diverse", "not_evaluated")
    )
    recurring = next(
        (
            issue
            for issue, n in issues.most_common()
            if n >= 3
            and len({r["topic"] for r in unresolved if r["verdict"] == issue and r["status"] != "promoted"}) >= 2
        ),
        None,
    )
    bias = sum(errors) / len(rows)
    signal = "insufficient"
    if len(rows) >= 4:
        signal = "overestimate" if bias >= 0.2 else "underestimate" if bias <= -0.2 else "no_alert"
    return {
        "samples": len(rows),
        "promotions": sum(r["status"] == "promoted" for r in rows),
        "brier": round(sum(error**2 for error in errors) / len(rows), 4),
        "bias": round(bias, 4),
        "signal": signal,
        "recurring_issue": recurring,
    }


def milestones(topics, ancestors, active, struggling, suspended):
    result = {}
    for key, deps in ancestors.items():
        history = topics.get(key, {}).get("journey")
        if not history:
            continue
        required = deps | {key}
        missing = required - active
        if required & suspended:
            status = "suspended"
        elif required & struggling:
            status = "needs_review"
        elif not missing:
            status = "achieved"
        else:
            status = "in_progress"
        result[key] = {
            "status": status,
            "started": history["started"],
            "last_at": history["rows"][-1]["at"],
            "attempts": history["attempts"],
            "completed": len(required & active),
            "total": len(required),
            "remaining": [t for t in ancestors if t in missing],
            "last_result": history["rows"][-1]["status"],
        }
    return result


def check_hypothesis(hypothesis, verdict, evidence, prior):
    """Test an observable prediction, never treat source agreement as proof of truth."""
    if verdict == "conflicting":
        return "conflicting"
    if verdict != "diverse":
        return "insufficient"
    if hypothesis == "source_agreement":
        return "supported"
    if prior is None:
        return "insufficient"
    return "supported" if evidence[0].claim.strip() == prior.artifact.strip() else "changed_claim"


def reflect(memory, status, quality, test):
    """Keep the latest unresolved issue per topic, and count independently checked recoveries."""
    issue = memory.get("open_issue")
    verdict = quality.get("verdict")
    if status in ("rejected", "no evidence", "unresolved evidence", "invalidated"):
        issue = verdict if verdict and verdict != "diverse" else "validation_failed"
        memory["open_issue"] = issue
        return "needs_review"
    if not issue:
        return "no_prior_issue"
    if status == "promoted" and verdict == "diverse" and test in ("supported", "changed_claim"):
        memory.pop("open_issue")
        memory["verified_recoveries"] = memory.get("verified_recoveries", 0) + 1
        return "verified_recovery"
    return "unresolved"


def evidence_patterns(rows):
    """Describe recurring outcomes across topics, retaining counterexamples in the denominator."""
    grouped = {}
    for row in rows:
        if row["verdict"] != "not_evaluated":
            grouped.setdefault((row["phase"], row["verdict"]), []).append(row)
    patterns = []
    for (phase, verdict), samples in sorted(grouped.items()):
        topics = len({r["topic"] for r in samples})
        if topics < 2 or len(samples) < 3:
            continue
        promoted = sum(r["status"] == "promoted" for r in samples)
        unchanged = sum(r["status"] == "unchanged" for r in samples)
        patterns.append(
            {
                "phase": phase,
                "evidence": verdict,
                "topics": topics,
                "attempts": len(samples),
                "promoted": promoted,
                "unchanged": unchanged,
                "unsuccessful": len(samples) - promoted - unchanged,
            }
        )
    return patterns
