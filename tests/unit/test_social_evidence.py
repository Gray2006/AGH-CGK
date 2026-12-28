"""Audit the published synthetic logs without loading model weights."""

from pathlib import Path


def test_timeline_records(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "examples"))
    from check_social import audit

    for name, hits, accepted, usage in [
        ("base", [6, 7, 9], 6, (3202, 452)),
        ("candidate", list(range(1, 11)), 3, (3403, 486)),
    ]:
        data = audit(root / "docs" / "evaluation" / f"social-14b-{name}.jsonl")
        assert data["recall_hits"] == hits
        assert (data["calls"], data["dialogue_calls"], data["drafts"]) == (30, 20, 10)
        assert data["captured"] == accepted
        assert (data["input_tokens"], data["output_tokens"]) == usage
        assert data["same_joy_opener"] == 5
        assert data["exact_repeated_replies"] == 0
