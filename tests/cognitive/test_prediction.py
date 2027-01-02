from dataclasses import replace

import pytest

from agh_cgk.cognitive.prediction import Forecast, PredictionArchive
from agh_cgk.cognitive.world import Fact, WorldLedger
from agh_cgk.runtime.budget import LeaseConflict


def test_real_later_observation_prediction_error_and_revocation(tmp_path):
    path = tmp_path / "world"
    world = WorldLedger(path)
    archive = PredictionArchive(path, world)
    f = Forecast("future", "scope", "notes", "lines", "work", "3", 1, 5, "rule-v1")
    assert archive.register(f, authorized=True)
    assert not archive.register(f, authorized=True)
    with pytest.raises(LeaseConflict):
        archive.evaluate(
            "scope", "future", known_ms=4, receipt="too-early", independently_verified=True, authorized=True
        )
    # Independently execute an actual local read. Prediction stored before file created.
    file = tmp_path / "notes.txt"
    file.write_text("one\ntwo\n")
    actual = str(len(file.read_text().splitlines()))
    world.record(Fact("actual", "scope", "notes", "lines", "work", actual, "measurement", 5, 6), authorized=True)
    archive = PredictionArchive(path, WorldLedger(path))
    assert (
        archive.evaluate(
            "scope", "future", known_ms=6, receipt="verified", independently_verified=True, authorized=True
        )["outcome"]
        == "missed"
    )
    assert not archive.review("scope", "future", receipt="verified", known_ms=6)["stale"]
    world.withdraw("scope", "measurement", authorized=True)
    review = archive.review("scope", "future", receipt="verified", known_ms=7)
    assert review == {
        "recorded_outcome": "missed",
        "current_outcome": "unknown",
        "stale": True,
        "policy_changed": False,
    }


def test_prediction_known_target_and_hypothesis_not_actual(tmp_path):
    path = tmp_path / "world"
    world = WorldLedger(path)
    a = PredictionArchive(path, world)
    f = Forecast("f", "scope", "room", "state", "work", "ready", 1, 5, "v1")
    a.register(f, authorized=True)
    world.record(
        Fact("h", "scope", "room", "state", "work", "ready", "hypothesis", 5, 6, kind="hypothesis"), authorized=True
    )
    assert (
        a.evaluate("scope", "f", known_ms=6, receipt="none", independently_verified=True, authorized=True)["outcome"]
        == "unknown"
    )
    world.record(Fact("o", "scope", "room", "state", "work", "ready", "observed", 5, 7), authorized=True)
    assert (
        a.evaluate("scope", "f", known_ms=7, receipt="actual", independently_verified=True, authorized=True)["outcome"]
        == "matched"
    )
    with pytest.raises(LeaseConflict):
        a.register(replace(f, case_id="leak", made_ms=7, due_ms=10), authorized=True)
    with pytest.raises(PermissionError):
        a.evaluate("scope", "f", known_ms=8, receipt="unverified", independently_verified=False, authorized=True)


def test_prediction_register_serializes_concurrent_evidence_writer(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    path = tmp_path / "world"
    world = WorldLedger(path)
    archive = PredictionArchive(path, world)
    with pytest.raises(ValueError):
        PredictionArchive(tmp_path / "other", world)
    started, completed = Event(), Event()
    original = world._resolve_in_db

    def writer():
        started.set()
        world.record(Fact("later", "scope", "room", "state", "work", "ready", "observed", 5, 6), authorized=True)
        completed.set()

    with ThreadPoolExecutor(max_workers=1) as executor:
        future = None

        def wrapped(db, *args, **kwargs):
            nonlocal future
            assert db.in_transaction
            if future is None:
                future = executor.submit(writer)
                assert started.wait(3)
                # The writer attempted a real second SQLite transaction and
                # cannot modify the shared snapshot until registration commits.
                assert not completed.wait(0.05)
            return original(db, *args, **kwargs)

        monkeypatch.setattr(world, "_resolve_in_db", wrapped)
        f = Forecast("f", "scope", "room", "state", "work", "ready", 1, 5, "v1")
        assert archive.register(f, authorized=True)
        future.result(timeout=5)
        assert completed.is_set()
    result = archive.evaluate("scope", "f", known_ms=6, receipt="r", independently_verified=True, authorized=True)
    assert result["outcome"] == "matched"
