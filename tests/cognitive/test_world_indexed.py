import random

from agh_cgk.cognitive.world import Fact, WorldLedger


def test_indexed_closure_matches_full_snapshot_across_revisions_and_revocation(tmp_path):
    world = WorldLedger(tmp_path / "world")
    slots = []
    for i in range(24):
        slot = (f"sensor-{i}", "value", "work")
        slots.append(slot)
        first = Fact(f"base-{i}", "private", *slot, str(i), f"source-{i}", 1, 1)
        world.record(first, authorized=True)
        if i % 3 == 0:
            world.record(
                Fact(f"rev-{i}", "private", *slot, str(i + 1), f"source-{i}", 4, 4, replaces=first.event_id),
                authorized=True,
            )
        if i % 4 == 0:
            world.record(Fact(f"other-{i}", "private", *slot, "conflict", f"alternate-{i}", 6, 6), authorized=True)
        derived = (f"derived-{i}", "status", "work")
        slots.append(derived)
        world.record(
            Fact(
                f"derived-{i}",
                "private",
                *derived,
                "ready",
                f"analysis-{i}",
                2,
                2,
                kind="verified",
                dependencies=(first.event_id,),
                verifier=f"check-{i}",
                receipt=f"receipt-{i}",
            ),
            authorized=True,
        )
        if i % 5 == 0:
            world.record(
                Fact(f"hyp-{i}", "private", *derived, "maybe", f"hypothesis-{i}", 3, 3, kind="hypothesis"),
                authorized=True,
            )
    slots.append(("missing", "status", "work"))
    world.record(Fact("other-scope", "other", *slots[0], "unrelated", "external", 1, 1), authorized=True)
    rng = random.Random(42)
    for round_id in range(2):
        for _ in range(60):
            requested = tuple(rng.sample(slots, rng.randint(1, 8)))
            effective = rng.randint(1, 9)
            known = rng.randint(1, 9)
            original = world.resolve_many("private", requested, effective_ms=effective, known_ms=known)
            indexed = world.resolve_indexed_many("private", requested, effective_ms=effective, known_ms=known)
            assert indexed == original
        if round_id == 0:
            world.withdraw("private", "source-0", authorized=True)
            world.withdraw("private", "source-5", authorized=True)


def test_indexed_relevant_bound_is_not_global_scope_bound(tmp_path):
    import sqlite3

    path = tmp_path / "world"
    world = WorldLedger(path)
    target = Fact("target", "private", "wanted", "value", "work", "yes", "owner", 1, 1)
    world.record(target, authorized=True)
    # Synthetic unrelated row fixture; the actual resolver is exercised.
    with sqlite3.connect(path) as db:
        db.executemany(
            "INSERT INTO world_facts VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                (
                    f"extra-{i}",
                    "private",
                    f"other-{i}",
                    "value",
                    "work",
                    "x",
                    f"source-{i}",
                    1,
                    1,
                    "observation",
                    "[]",
                    None,
                    None,
                    None,
                )
                for i in range(10001)
            ),
        )
    slot = target.slot
    assert world.resolve_many("private", (slot,), effective_ms=2, known_ms=2)[slot]["state"] == "deferred"
    assert world.resolve_indexed_many("private", (slot,), effective_ms=2, known_ms=2)[slot]["value"] == "yes"
    with sqlite3.connect(path) as db:
        db.execute("UPDATE world_facts SET subject='wanted' WHERE event_id LIKE 'extra-%'")
    assert world.resolve_indexed_many("private", (slot,), effective_ms=2, known_ms=2)[slot]["state"] == "deferred"
