from dataclasses import replace

import pytest

from agh_cgk.cognitive.experience import ExperienceArchive, Trial
from agh_cgk.runtime.budget import LeaseConflict


def test_capability_requires_independent_heldout_and_keeps_failures(tmp_path):
    path = tmp_path / "experience"
    db = ExperienceArchive(path)
    first = Trial("r", "scope", "vocabulary", "local", "v1", "s1", False, "pass", 0, 2)
    db.record(first, independently_verified=True, authorized=True)
    assert db.capability("scope", "vocabulary", "local", "v1", minimum_samples=1)["samples"] == 0
    with pytest.raises(PermissionError):
        db.record(replace(first, receipt="r2", sample="s2"), independently_verified=False, authorized=True)
    with pytest.raises(LeaseConflict):
        db.record(replace(first, receipt="r2", held_out=True), independently_verified=True, authorized=True)
    for i, result in enumerate(("pass", "fail", "unknown")):
        t = replace(
            first,
            receipt=f"t{i}",
            sample=f"held{i}",
            held_out=True,
            outcome=result,
            tokens=None if result == "unknown" else 2,
        )
        assert db.record(t, independently_verified=True, authorized=True)
        assert not db.record(t, independently_verified=True, authorized=True)
    db = ExperienceArchive(path)
    out = db.capability("scope", "vocabulary", "local", "v1", minimum_samples=2)
    assert out["samples"] == 3 and out["passed"] == 1 and out["unknown"] == 1
    assert out["pass_rate"] == "1/3" and out["tokens"] is None
    assert out["state"] == "insufficient" and not out["policy_changed"]
    assert db.capability("other", "vocabulary", "local", "v1")["samples"] == 0
