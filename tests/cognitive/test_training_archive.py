import json
import os
import sqlite3
import subprocess
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from test_learning import source

from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.learning import Case
from agh_cgk.cognitive.training_archive import TrainingArchive
from agh_cgk.runtime.budget import LeaseConflict
from agh_cgk.runtime.capacity import Capacity


def make(path, principal="alice", scope="private", training=True):
    demands = {n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience")}
    if training:
        demands["training"] = Capacity(memory_bytes=10)
    return CognitiveKernel(
        path,
        principal=principal,
        scope=scope,
        total_tokens=1000,
        foreground_tokens=200,
        slots=3,
        capacity=Capacity(memory_bytes=100),
        protected=Capacity(),
        module_demands=demands,
    )


def test_durable_candidate_recovery_and_revoke(tmp_path):
    path = tmp_path / "kernel"
    k = make(path)
    rows = tuple(source())
    with pytest.raises(PermissionError):
        k.retain_training(rows, independently_verified=False, authorized=True)
    assert not k.status()["modules"]
    assert k.retain_training(rows, independently_verified=True, authorized=True) == len(rows)
    assert k.retain_training(rows, independently_verified=True, authorized=True) == 0
    book = k.fit_training(allowed_attributes=("ordering",), authorized=True)
    assert book.predict(Case("new", "labels", (("ordering", "first"),), "newinput")) == "stable"
    k.trim()
    resumed = make(path)
    assert resumed.fit_training(allowed_attributes=("ordering",), authorized=True) == book
    assert resumed.budget.snapshot()["remaining_tokens"] == 1000
    # Test reuse across a completely new OS process and actual reinduction.
    import agh_cgk

    code = """
import json,sys
from pathlib import Path
from agh_cgk.cognitive.training_archive import TrainingArchive
from agh_cgk.cognitive.learning import Case
a=TrainingArchive(Path(sys.argv[1]),"alice","private")
b=a.fit(allowed_attributes=("ordering",),authorized=True)
print(json.dumps({"digest":b.training_digest,
 "method":b.predict(Case("new","labels",(("ordering","first"),),"newinput"))}))
"""
    env = {**os.environ, "PYTHONPATH": str(Path(agh_cgk.__file__).resolve().parents[1])}
    result = subprocess.run(
        [sys.executable, "-c", code, str(path)], env=env, capture_output=True, text=True, timeout=15, check=True
    )
    assert json.loads(result.stdout) == {"digest": book.training_digest, "method": "stable"}
    assert resumed.withdraw_training(rows[0].receipt, authorized=True)
    with pytest.raises(LeaseConflict):
        resumed.retain_training((rows[0],), independently_verified=True, authorized=True)
    with pytest.raises(LeaseConflict):
        resumed.retain_training(
            (replace(rows[0], receipt="new-receipt"),), independently_verified=True, authorized=True
        )
    current = resumed.fit_training(allowed_attributes=("ordering",), authorized=True)
    assert current.training_digest != book.training_digest
    assert current.predict(Case("new", "labels", (("ordering", "first"),), "newinput")) is None
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT COUNT(*) FROM cognitive_training").fetchone()[0] == len(rows) - 1
        assert (
            db.execute(
                "SELECT COUNT(*) FROM cognitive_training WHERE payload LIKE ?", (f'%"{rows[0].receipt}"%',)
            ).fetchone()[0]
            == 0
        )


def test_training_scope_optional_and_transaction_rollback(tmp_path):
    path = tmp_path / "kernel"
    k = make(path, training=False)
    with pytest.raises(LeaseConflict):
        k.retain_training(source(), independently_verified=True, authorized=True)
    with pytest.raises(PermissionError):
        TrainingArchive(path, "bob", "private")
    with pytest.raises(PermissionError):
        TrainingArchive(tmp_path / "unbound", "alice", "private")
    k = make(path)
    rows = tuple(source())
    k.retain_training((rows[0],), independently_verified=True, authorized=True)
    invalid = replace(rows[0], case=replace(rows[0].case, case_id="different"))
    with pytest.raises(LeaseConflict):
        k.retain_training((rows[1], invalid), independently_verified=True, authorized=True)
    assert TrainingArchive(path, "alice", "private").records(authorized=True) == (rows[0],)
    with pytest.raises(ValueError):
        k.retain_training((replace(rows[1], split="holdout"),), independently_verified=True, authorized=True)
    assert not k.withdraw_training("not-arrived", authorized=True)
    with pytest.raises(LeaseConflict):
        k.retain_training((replace(rows[1], receipt="not-arrived"),), independently_verified=True, authorized=True)


def test_training_byte_bound_and_tamper_fence(tmp_path, monkeypatch):
    import agh_cgk.cognitive.training_archive as archive

    path = tmp_path / "kernel"
    k = make(path)
    row = source()[0]
    with monkeypatch.context() as patch:
        patch.setattr(archive, "_MAX_ARCHIVE_BYTES", 4)
        with pytest.raises(ValueError):
            k.retain_training((row,), independently_verified=True, authorized=True)
    a = TrainingArchive(path, "alice", "private")
    assert not a.records(authorized=True)
    k.retain_training((row,), independently_verified=True, authorized=True)
    with sqlite3.connect(path) as db:
        db.execute("UPDATE cognitive_training SET payload='{}'")
    with pytest.raises(LeaseConflict):
        a.records(authorized=True)
