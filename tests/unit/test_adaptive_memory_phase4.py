"""Frozen holdout, exact fallback and process-local fault-latch tests."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import shutil
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from time import sleep
from types import ModuleType

import pytest

from agh_cgk.user_relation.adaptive_memory import AdaptiveMemoryBackend
from agh_cgk.user_relation.native_memory import MemoryBackendStatus as Status
from agh_cgk.user_relation.native_memory import NativeMemoryBackend
from agh_cgk.user_relation.notebook import LocalNotebook
from agh_cgk.user_relation.semantic import SemanticDetector

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "phase8_cgk"
HOLDOUT_SHA = "bcd5518985e7bfb40a973d684dcd17f43a87f78761f2fd3735f5186571c13eaf"
POLICY_SHA = "d55d1c06ed21bc610fc75f387905c45b5822285b650f0272c0cb980a59da458d"
spec = importlib.util.spec_from_file_location(
    "agh_cgk.user_relation._phase4_original_notebook", ROOT / "notebook.py"
)
assert spec and spec.loader
old = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = old
spec.loader.exec_module(old)


def heldout():
    fixture = ROOT / "heldout-shapes.json"
    assert hashlib.sha256(fixture.read_bytes()).hexdigest() == HOLDOUT_SHA
    assert hashlib.sha256((fixture.parent / "policy.json").read_bytes()).hexdigest() == POLICY_SHA
    return json.loads(fixture.read_text())["scenarios"]


def reference_rank(q, rows):
    book = old.LocalNotebook("unused")
    detector = SemanticDetector(None)
    return sorted(((book.score(q, b, detector), b) for b in rows), reverse=True)


def fake(version, counts):
    module = ModuleType("fault_fixture_only")
    module.SCHEMA_VERSION = version
    module.counts = counts
    return NativeMemoryBackend(module=module)


def dense():
    row = ("实验草稿记录测试方案验证讨论材料" * 20)[:180]
    return "设计结构测试样例方案计划", [row for _ in range(64)]


def test_frozen_holdout_complete_ordered_scores_and_routes():
    pytest.importorskip("_cgk_memory_native")
    adaptive = AdaptiveMemoryBackend()
    auto = LocalNotebook("unused", lexical_backend=adaptive)
    force = LocalNotebook("unused", lexical_backend=NativeMemoryBackend())
    expected_native = 0
    expected_python = 0
    for scenario in heldout():
        rows = scenario["rows"]
        for q in scenario["queries"]:
            assert AdaptiveMemoryBackend.eligible(q, rows) is scenario["expected_native"]
            target = reference_rank(q, rows)
            assert auto._rank_notes(q, rows, SemanticDetector(None)) == target
            assert force._rank_notes(q, rows, SemanticDetector(None)) == target
            assert force.lexical_backend_status is Status.NATIVE
            if scenario["expected_native"]:
                expected_native += 1
                assert auto.lexical_backend_status is Status.NATIVE
            else:
                expected_python += 1
                assert auto.lexical_backend_status is Status.PYTHON_INELIGIBLE
    stat = adaptive.telemetry()
    assert expected_native == 96 and expected_python == 336
    assert stat.native_attempts == stat.native_successes == expected_native
    assert stat.python_ineligible == expected_python and stat.native_fallbacks == 0
    assert stat.fault is None


def test_small_queries_never_initialize_native():
    calls = []

    def unexpected():
        calls.append("factory")
        raise AssertionError("small path must not touch native")

    adaptive = AdaptiveMemoryBackend(native_factory=unexpected)
    small = LocalNotebook("unused", lexical_backend=adaptive)
    default = LocalNotebook("unused")
    q, rows = "结构", ["结构设计"]
    target = reference_rank(q, rows)
    assert default._rank_notes(q, rows, SemanticDetector(None)) == target
    assert default.lexical_backend_status is None
    assert small._rank_notes(q, rows, SemanticDetector(None)) == target
    assert small.lexical_backend_status is Status.PYTHON_INELIGIBLE
    assert not calls and adaptive.telemetry().native_attempts == 0


def test_native_unavailable_latches_lazily(monkeypatch):
    from agh_cgk.user_relation import native_memory

    calls = []

    def missing(*args):
        calls.append("load")
        raise ImportError("fixture")

    monkeypatch.setattr(native_memory, "import_module", missing)
    backend = AdaptiveMemoryBackend()
    q, rows = dense()
    assert AdaptiveMemoryBackend.eligible(q, rows)
    assert backend.measure(q, rows[:1]).status is Status.PYTHON_INELIGIBLE
    assert not calls
    assert backend.measure(q, rows).status is Status.UNAVAILABLE
    assert backend.measure(q, rows).status is Status.PYTHON_LATCHED
    assert calls == ["load"]
    stat = backend.telemetry()
    assert (stat.native_attempts, stat.native_successes, stat.native_fallbacks, stat.fault_latches) == (1, 0, 1, 1)
    assert stat.fault is Status.UNAVAILABLE and stat.python_latched == 1


@pytest.mark.parametrize(
    ("schema", "counts", "expected"),
    [(2, lambda *_: (0, []), Status.INVALID_SCHEMA), (1, lambda *_: (0, [1]), Status.INVALID_RESULT)],
)
def test_native_interface_fault_latches(schema, counts, expected):
    backend = AdaptiveMemoryBackend(native_factory=lambda: fake(schema, counts))
    row_q, rows = dense()
    assert backend.measure(row_q, rows).status is expected
    assert backend.measure(row_q, rows).status is Status.PYTHON_LATCHED
    assert backend.telemetry().fault is expected


def test_factory_exception_and_reset_explicit():
    pytest.importorskip("_cgk_memory_native")
    factories = []

    def factory():
        factories.append("call")
        if len(factories) == 1:
            raise RuntimeError("fixture")
        return NativeMemoryBackend()

    backend = AdaptiveMemoryBackend(native_factory=factory)
    q, rows = dense()
    assert backend.measure(q, rows).status is Status.NATIVE_ERROR
    assert backend.measure(q, rows).status is Status.PYTHON_LATCHED
    assert len(factories) == 1
    assert backend.measure(q, rows[:4]).status is Status.PYTHON_INELIGIBLE
    backend.reset_fault()
    assert backend.measure(q, rows).status is Status.NATIVE
    stat = backend.telemetry()
    assert stat.native_attempts == 2 and stat.native_successes == 1
    assert stat.fault_latches == stat.explicit_resets == stat.python_latched == stat.python_ineligible == 1
    assert stat.fault is None


def test_nonfatal_input_refusal_does_not_latch():
    native = pytest.importorskip("_cgk_memory_native")

    calls = []

    def once(q, rows):
        calls.append("native")
        if len(calls) == 1:
            raise ValueError("supported fixture refusal")
        return native.counts(q, rows)

    backend = AdaptiveMemoryBackend(native_factory=lambda: fake(1, once))
    q, rows = dense()
    assert backend.measure(q, rows).status is Status.UNSUPPORTED_INPUT
    assert backend.telemetry().fault is None
    assert backend.measure(q, rows).status is Status.NATIVE
    assert calls == ["native", "native"]


def test_fault_is_atomic_across_threads_and_instances():
    pytest.importorskip("_cgk_memory_native")
    calls = []

    def fail(*args):
        calls.append("native")
        sleep(0.01)
        raise RuntimeError("fixture")

    backend = AdaptiveMemoryBackend(native_factory=lambda: fake(1, fail))
    q, rows = dense()
    with ThreadPoolExecutor(max_workers=8) as executor:
        results = list(executor.map(lambda _: backend.measure(q, rows).status, range(8)))
    assert results.count(Status.NATIVE_ERROR) == 1
    assert results.count(Status.PYTHON_LATCHED) == 7
    assert calls == ["native"]
    other = AdaptiveMemoryBackend()
    assert other.measure(q, rows).status is Status.NATIVE
    assert other.telemetry().fault is None
    assert backend.telemetry().fault is Status.NATIVE_ERROR


def test_native_error_fallback_full_ordered_score_and_latched():
    def fail(*_):
        raise RuntimeError("fixture")

    backend = AdaptiveMemoryBackend(native_factory=lambda: fake(1, fail))
    book = LocalNotebook("unused", lexical_backend=backend)
    q, rows = dense()
    target = reference_rank(q, rows)
    assert book._rank_notes(q, rows, SemanticDetector(None)) == target
    assert book.lexical_backend_status is Status.NATIVE_ERROR
    assert book._rank_notes(q, rows, SemanticDetector(None)) == target
    assert book.lexical_backend_status is Status.PYTHON_LATCHED


def test_mixed_rows_and_type_boundary():
    q, rows = dense()
    assert len(q) == 12 and len(rows[0]) >= 180
    # One length out of envelope must exclude the complete call.
    rows[-1] = rows[-1][:179]
    assert not AdaptiveMemoryBackend.eligible(q, rows)
    rows[-1] = "甲" * 201
    assert not AdaptiveMemoryBackend.eligible(q, rows)
    assert not AdaptiveMemoryBackend.eligible(q, tuple(rows))
    rows[-1] = "甲" * 180
    assert AdaptiveMemoryBackend.eligible(q, rows)
    assert not AdaptiveMemoryBackend.eligible(q[:-1], rows)
    assert not AdaptiveMemoryBackend.eligible(q + "甲" * 9, rows)


def test_actual_notebook_and_relation_copy_rollback_privacy(tmp_path):
    pytest.importorskip("_cgk_memory_native")
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.loop import CGKContext
    from agh_cgk.relation import RelationLayer

    clock = FakeClock()
    now = clock.now_ms()
    scenario = heldout()[-1]
    stable_path, copy = tmp_path / "stable.db", tmp_path / "candidate.db"
    stable = old.LocalNotebook(stable_path)
    for row in scenario["rows"]:
        assert stable.handle("记住:" + row, now)[0] == "saved"
    original = stable_path.read_bytes()
    shutil.copyfile(stable_path, copy)
    backend = AdaptiveMemoryBackend()
    candidate = LocalNotebook(copy, lexical_backend=backend)
    relation = RelationLayer(CGKContext(clock=clock), notebook=candidate)
    q = scenario["queries"][0]
    expected = stable.handle("回忆:" + q, now)
    result = relation.converse(user_message="回忆:" + q)
    assert expected[0] == "recalled" and scenario["rows"][0] in result["text"]
    assert candidate.lexical_backend_status is Status.NATIVE
    before = backend.telemetry()
    assert candidate.handle("回忆:" + q, now, private=True)[0] == "private"
    assert backend.telemetry() == before
    assert candidate.handle("忘掉:" + scenario["rows"][-1], now)[0] == "deleted"
    assert candidate.handle("回忆:" + q, now) == expected
    assert candidate.lexical_backend_status is Status.PYTHON_INELIGIBLE
    assert stable_path.read_bytes() == original and copy.read_bytes() != original
    # Stable independently reopens the unchanged original after candidate copy changes.
    assert old.LocalNotebook(stable_path).handle("回忆:" + q, now) == expected
    assert stable_path.read_bytes() == original


def test_actual_faulted_notebook_rolls_to_python_then_latched(tmp_path):
    scenario = heldout()[-1]
    path = tmp_path / "stable.db"
    stable = old.LocalNotebook(path)
    for row in scenario["rows"]:
        assert stable.handle("记住:" + row, 1000)[0] == "saved"
    altered = tmp_path / "copy.db"
    shutil.copyfile(path, altered)

    def fail(*_):
        raise RuntimeError("fixture")

    backend = AdaptiveMemoryBackend(native_factory=lambda: fake(1, fail))
    candidate = LocalNotebook(altered, lexical_backend=backend)
    original = path.read_bytes()
    for idx, expected_status in enumerate((Status.NATIVE_ERROR, Status.PYTHON_LATCHED)):
        q = scenario["queries"][idx]
        assert candidate.handle("回忆:" + q, 1000) == stable.handle("回忆:" + q, 1000)
        assert candidate.lexical_backend_status is expected_status
    assert path.read_bytes() == altered.read_bytes() == original


def test_frozen_blocked_note_not_bypassed_and_actual_shape_ineligible(tmp_path):
    # Frozen random fixture happens to contain an existing denied term. Do
    # not mutate fixture/policy or write via SQLite; the actual row count
    # after original admission determines the route.
    scenario = heldout()[-2]
    stable_path = tmp_path / "stable.db"
    stable = old.LocalNotebook(stable_path)
    states = [stable.handle("记住:" + row, 1000)[0] for row in scenario["rows"]]
    assert states.count("blocked") == 1 and states.count("saved") == 63
    candidate_path = tmp_path / "copy.db"
    shutil.copyfile(stable_path, candidate_path)
    backend = AdaptiveMemoryBackend()
    candidate = LocalNotebook(candidate_path, lexical_backend=backend)
    query = "回忆:" + scenario["queries"][0]
    assert candidate.handle(query, 1000) == stable.handle(query, 1000)
    assert candidate.lexical_backend_status is Status.PYTHON_INELIGIBLE
    assert backend.telemetry().native_attempts == 0
    assert candidate_path.read_bytes() == stable_path.read_bytes()


def test_frozen_blocked_query_does_not_enter_router(tmp_path):
    scenario = heldout()[-1]
    stable_path = tmp_path / "stable.db"
    stable = old.LocalNotebook(stable_path)
    for body in scenario["rows"]:
        assert stable.handle("记住:" + body, 1000)[0] == "saved"
    blocked = [q for q in scenario["queries"] if stable.handle("回忆:" + q, 1000)[0] == "blocked"]
    assert len(blocked) == 1
    target = tmp_path / "copy.db"
    shutil.copyfile(stable_path, target)
    backend = AdaptiveMemoryBackend()
    candidate = LocalNotebook(target, lexical_backend=backend)
    before = backend.telemetry()
    assert candidate.handle("回忆:" + blocked[0], 1000) == stable.handle("回忆:" + blocked[0], 1000)
    assert backend.telemetry() == before
    assert candidate.lexical_backend_status is None
