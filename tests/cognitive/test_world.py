from dataclasses import replace

import pytest

from agh_cgk.cognitive.world import Fact, WorldLedger
from agh_cgk.runtime.budget import LeaseConflict


def fact(i, subject, value, **changes):
    return replace(Fact(i, "workspace", subject, "status", "project", value, "source-" + i, 1, 1), **changes)


def get(db, subject, **changes):
    kw = {"effective_ms": 10, "known_ms": 10}
    return db.resolve("workspace", subject, "status", "project", **{**kw, **changes})


def test_dependency_revision_and_time(tmp_path):
    p = tmp_path / "world"
    db = WorldLedger(p)
    a = fact("a", "room", "east")
    b = fact("b", "meeting", "east plan", dependencies=("a",), kind="verified", verifier="review", receipt="r1")
    db.record(a, authorized=True)
    db.record(b, authorized=True)
    db = WorldLedger(p)
    assert get(db, "meeting")["value"] == "east plan"
    new = replace(a, event_id="c", value="west", replaces="a", effective_ms=5, recorded_ms=7)
    db.record(new, authorized=True)
    assert get(db, "room", effective_ms=4)["value"] == "east"
    assert get(db, "room", known_ms=6)["value"] == "east"
    assert get(db, "room")["value"] == "west"
    assert get(db, "meeting")["state"] == "unknown"
    assert get(db, "meeting", known_ms=6)["value"] == "east plan"
    db.record(
        replace(
            b,
            event_id="d",
            value="west plan",
            dependencies=("c",),
            replaces="b",
            effective_ms=8,
            recorded_ms=8,
            receipt="r2",
        ),
        authorized=True,
    )
    assert get(db, "meeting")["value"] == "west plan"


def test_conflict_propagates_and_revocation_no_rebinding(tmp_path):
    db = WorldLedger(tmp_path / "world")
    db.record(fact("a", "room", "east"), authorized=True)
    db.record(
        fact("b", "meeting", "east plan", dependencies=("a",), kind="verified", verifier="review", receipt="rb"),
        authorized=True,
    )
    db.record(fact("c", "room", "west"), authorized=True)
    assert get(db, "room")["state"] == "conflict"
    assert get(db, "meeting")["state"] == "unknown"
    db.withdraw("workspace", "source-c", authorized=True)
    assert get(db, "meeting")["value"] == "east plan"
    db.withdraw("workspace", "source-a", authorized=True)
    assert get(db, "meeting")["state"] == "unknown"
    with pytest.raises(LeaseConflict):
        db.record(fact("a", "room", "east", source="alternate"), authorized=True)


def test_hypothesis_never_evidence_or_self_verification(tmp_path):
    db = WorldLedger(tmp_path / "world")
    h = fact("h", "weather", "rain", kind="hypothesis")
    db.record(h, authorized=True)
    assert get(db, "weather")["state"] == "unverified"
    db.record(
        fact("p", "meeting", "indoor", dependencies=("h",), kind="verified", verifier="review", receipt="rp"),
        authorized=True,
    )
    assert get(db, "meeting")["state"] == "unknown"
    with pytest.raises(ValueError):
        replace(h, kind="verified", verifier=h.source, receipt="r")
    db.record(
        replace(
            h,
            event_id="v",
            kind="verified",
            verifier="different-source",
            receipt="r",
            replaces="h",
            effective_ms=2,
            recorded_ms=2,
        ),
        authorized=True,
    )
    assert get(db, "weather")["value"] == "rain"
    assert get(db, "meeting")["state"] == "unknown"
    db.withdraw("workspace", h.source, authorized=True)
    with pytest.raises(LeaseConflict):
        db.record(fact("z", "other", "rain", kind="verified", verifier="review", receipt="r"), authorized=True)


def test_scope_and_future_dependency(tmp_path):
    db = WorldLedger(tmp_path / "world")
    db.record(fact("a", "room", "east", scope="other"), authorized=True)
    with pytest.raises(LeaseConflict):
        db.record(
            fact("b", "room", "east", dependencies=("a",), kind="verified", verifier="review", receipt="rb"),
            authorized=True,
        )
    with pytest.raises(PermissionError):
        db.record(fact("b", "room", "east"), authorized=False)
    db.record(fact("later", "room", "east", recorded_ms=10), authorized=True)
    with pytest.raises(LeaseConflict):
        db.record(
            fact("early", "plan", "east", dependencies=("later",), kind="verified", verifier="review", receipt="re"),
            authorized=True,
        )


def test_slot_cycle_defers(tmp_path):
    db = WorldLedger(tmp_path / "world")
    db.record(fact("a", "A", "one"), authorized=True)
    db.record(
        fact("b", "B", "two", dependencies=("a",), kind="verified", verifier="review", receipt="rb"), authorized=True
    )
    db.record(
        fact(
            "c",
            "A",
            "three",
            source="source-a",
            replaces="a",
            dependencies=("b",),
            kind="verified",
            verifier="review",
            receipt="rc",
            effective_ms=2,
            recorded_ms=2,
        ),
        authorized=True,
    )
    assert get(db, "A")["state"] == "deferred"
    assert get(db, "B")["state"] == "deferred"


def test_agh_shared_snapshot_rejects_conflicts_and_stale_support(tmp_path):
    from agh_cgk.cognitive.decision import Claim, Perspective, decide

    db = WorldLedger(tmp_path / "world")
    a = fact("a", "room", "east")
    db.record(a, authorized=True)
    good = Perspective("good", "安排东厅", (Claim(a.slot, "east", ("a",)),), 8500, True)
    invalid = Perspective("bad", "安排西厅", (Claim(a.slot, "west", ("a",)),), 9999, True)
    r = decide(db, "workspace", (good, invalid), effective_ms=10, known_ms=10, authorized=True)
    assert r["state"] == "recommended" and r["winner"] == "good"
    assert r["rejected"] == {"bad": ("contradicted",)}
    assert r["external_action_authorized"] is False and r["agh_version"]["agh"]
    db.record(replace(a, event_id="b", value="west", replaces="a", effective_ms=2, recorded_ms=2), authorized=True)
    r = decide(db, "workspace", (good, invalid), effective_ms=10, known_ms=10, authorized=True)
    assert r["state"] == "deferred"
    assert r["rejected"] == {"good": ("contradicted",), "bad": ("stale_support",)}


def test_agh_tie_retains_dissent(tmp_path):
    from agh_cgk.cognitive.decision import Claim, Perspective, decide

    db = WorldLedger(tmp_path / "world")
    a = fact("a", "room", "east")
    db.record(a, authorized=True)
    claim = Claim(a.slot, "east", ("a",))
    rows = (Perspective("a", "plan A", (claim,), 8000, True), Perspective("b", "plan B", (claim,), 8000, True))
    r = decide(db, "workspace", rows, effective_ms=10, known_ms=10, authorized=True)
    assert r["state"] == "deferred" and r["winner"] is None
    assert set(r["ranking"]) == {"a", "b"}
