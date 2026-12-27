"""Chronological, per-scene proposal and holdout checks. No model-generated instructions."""

from collections import defaultdict

from .continuity import STYLES


def evaluate(rows, ratings):
    """Select once at the first eligible prefix, assess only on later deliveries."""
    histories = defaultdict(lambda: defaultdict(list))
    trials = {}
    for rid, row in rows.items():
        scene, style = row["scene"], row["style"]
        if not row["model_calls"] or not row["strategy"] or style not in STYLES:
            continue
        trial = trials.get(scene)
        if trial and style == trial["candidate"] and row["flags"]:
            trial["warning"] = True
        signal = ratings.get(rid)
        if row["flags"] or signal not in ("liked", "accepted", "corrected", "disliked"):
            continue
        positive = int(signal in ("liked", "accepted"))
        if trial:
            if style in (trial["baseline"], trial["candidate"]):
                trial["votes"][style].append(positive)
            continue
        if style == "playful" and scene not in ("joy", "relief"):
            continue
        history = histories[scene]
        history[style].append(positive)
        eligible = sorted((sum(v[-4:]), key) for key, v in history.items() if len(v) >= 4)
        if len(eligible) < 2 or eligible[0][0] > 1 or eligible[-1][0] < 3:
            continue
        (low, baseline), (high, candidate) = eligible[0], eligible[-1]
        trials[scene] = {
            "baseline": baseline,
            "candidate": candidate,
            "discovery": [low, high],
            "votes": {baseline: [], candidate: []},
            "warning": False,
        }
    for trial in trials.values():
        votes = trial.pop("votes")
        old, new = votes[trial["baseline"]], votes[trial["candidate"]]
        trial["validation_samples"] = [len(old), len(new)]
        trial["validation_positive"] = [sum(old[:4]), sum(new[:4])]
        if trial.pop("warning") or new[-2:] == [0, 0]:
            result = "paused"
        elif min(len(old), len(new)) < 4:
            result = "pending"
        elif sum(new[:4]) < 3 or sum(new[:4]) - sum(old[:4]) < 2:
            result = "rejected"
        elif sum(new[-4:]) < 3 or sum(new[-4:]) - sum(old[-4:]) < 2:
            result = "paused"
        else:
            result = "validated"
        trial["status"] = result
    return trials
