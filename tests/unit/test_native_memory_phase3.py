"""Exact lexical and actual DB-entry parity for an optional no-state native kernel."""
from __future__ import annotations

import importlib.util
import random
import sqlite3
import sys
from pathlib import Path
from types import ModuleType

import pytest

from agh_cgk.user_relation.native_memory import MemoryBackendStatus, NativeMemoryBackend
from agh_cgk.user_relation.notebook import DAY, LocalNotebook
from agh_cgk.user_relation.semantic import SemanticDetector

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "phase8_cgk"
spec = importlib.util.spec_from_file_location(
    "agh_cgk.user_relation._phase3_original_notebook", ROOT / "notebook.py"
)
assert spec and spec.loader
old = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = old
spec.loader.exec_module(old)


@pytest.fixture
def backend():
    _cgk_memory_native = pytest.importorskip("_cgk_memory_native")

    return NativeMemoryBackend(module=_cgk_memory_native)


def original_rank(book, q, rows, detector):
    return sorted(((book.score(q, b, detector), b) for b in rows), reverse=True)


def test_exact_counts_scores_and_sorting(backend):
    samples = [
        ("Straße", ["STRASSE", "strass", "straß", "aß", "ßß"]),
        ("Σίσυφος", ["ΣΊΣΥΦΟΣ", "ΣΙΣΎΦΟΣ", "σισυφος", "ΟΣς"]),
        ("𠀀😀甲乙", ["𠀀😀乙甲", "𠀀甲乙", "甲乙😀𠀀", "甲_乙"]),
        ("é e\u0301", ["É e\u0301", "e\u0301 é", "é e", "e\u0301"]),
        ("甲_乙", ["甲_乙", "甲乙", "甲 乙", "乙_甲"]),
        ("a,b", ["ab", "a,b", "a.b"]),
        ("", []),
        ("", ["", "任意字符串"]),
        ("alpha beta", ["alpha gam", "beta delta"] * 32),
        ("ß" * 200, ["ß" * 199 + "甲", "a" * 200]),
    ]
    rng = random.Random(310014)
    alphabet = "甲乙丙丁戊己庚辛研发计划思考_ AaIıİéÉßΣσςξǅ𠀀😀，。;\t\n\x00\x1c/\u0301١٢¼"
    def text(length):
        return "".join(rng.choices(alphabet, k=length))

    for index in range(256):
        q = text(rng.randrange(0, 200))
        rows = [text(rng.randrange(0, 200)) for _ in range(rng.randrange(0, 65))]
        if index % 9 == 0 and len(rows) < 64:
            rows.append(q)
        samples.append((q, rows))
    reference = old.LocalNotebook("unused")
    candidate = LocalNotebook("unused", lexical_backend=backend)
    for q, rows in samples:
        want = original_rank(reference, q, rows, SemanticDetector(None))
        got = candidate._rank_notes(q, rows, SemanticDetector(None))
        assert got == want
        assert candidate.lexical_backend_status is MemoryBackendStatus.NATIVE
        attempt = backend.measure(q, rows)
        qp = old.pairs(q)
        assert attempt.denominator_pairs == len(qp)
        assert attempt.counts == tuple(None if q.casefold() in b.casefold() else len(qp & old.pairs(b)) for b in rows)


@pytest.mark.parametrize("mode", ["normal", "failure", "malformed"])
def test_encoder_order_direct_skip_and_score_exact(backend, mode):
    old_calls, new_calls = [], []
    def encoder(calls):
        def encode(text):
            calls.append(text)
            if mode == "failure" and text.startswith("坏"):
                raise RuntimeError("fixture")
            if mode == "malformed" and text.startswith("坏"):
                return (float("nan"), 1)
            return (len(text) * 0.13 - 0.5, 11, sum(map(ord, text)) % 31 / 7)
        return encode

    q = "研究计划"
    rows = ["研究计划", "旧研究计划记录", "研究笔记", "未来计划", "坏数据报告", "计划方案", "无关"]
    ref = old.LocalNotebook("unused")
    candidate = LocalNotebook("unused", lexical_backend=backend)
    want = original_rank(ref, q, rows, SemanticDetector(encoder(old_calls)))
    got = candidate._rank_notes(q, rows, SemanticDetector(encoder(new_calls)))
    assert got == want and old_calls == new_calls
    assert "研究计划" in old_calls and "旧研究计划记录" not in old_calls
    assert candidate.lexical_backend_status is MemoryBackendStatus.NATIVE


def fake(schema, fn):
    mod = ModuleType("fake_extension")
    mod.SCHEMA_VERSION = schema
    mod.counts = fn
    return mod


@pytest.mark.parametrize(
    ("module", "status"),
    [
        (fake(2, lambda *_: (1, [])), MemoryBackendStatus.INVALID_SCHEMA),
        (fake(1, lambda *_: (1, [2])), MemoryBackendStatus.INVALID_RESULT),
        (fake(1, lambda *_: (False, [0])), MemoryBackendStatus.INVALID_RESULT),
        (fake(1, lambda *_: (1, [])), MemoryBackendStatus.INVALID_RESULT),
        (fake(1, lambda *_: (1, [-1])), MemoryBackendStatus.INVALID_RESULT),
    ],
)
def test_bad_native_schema_and_count_falls_back(module, status):
    source = old.LocalNotebook("unused")
    book = LocalNotebook("unused", lexical_backend=NativeMemoryBackend(module=module))
    q, rows = "甲乙", ["甲丙"]
    assert book._rank_notes(q, rows, SemanticDetector(None)) == original_rank(source, q, rows, SemanticDetector(None))
    assert book.lexical_backend_status is status


def test_missing_import_default_no_import_and_broken_import(monkeypatch):
    from agh_cgk.user_relation import native_memory

    def absent(*args):
        raise ImportError("fixture")
    monkeypatch.setattr(native_memory, "import_module", absent)
    book = LocalNotebook("unused")
    book._rank_notes("甲乙", ["甲丙"], SemanticDetector(None))
    assert book.lexical_backend_status is None
    backend = NativeMemoryBackend()
    assert backend.measure("甲乙", []).status is MemoryBackendStatus.UNAVAILABLE
    def broken(*args):
        raise RuntimeError("fixture")
    monkeypatch.setattr(native_memory, "import_module", broken)
    assert NativeMemoryBackend().measure("甲乙", []).status is MemoryBackendStatus.NATIVE_ERROR


def test_bad_size_cutoff_and_native_exception(backend):
    assert backend.measure("甲" * 201, []).status is MemoryBackendStatus.UNSUPPORTED_INPUT
    assert backend.measure("甲乙", ["甲"] * 65).status is MemoryBackendStatus.UNSUPPORTED_INPUT
    assert NativeMemoryBackend(min_rows=2).measure("甲乙", ["甲丙"]).status is MemoryBackendStatus.TOO_SMALL
    def bad(*args):
        raise RuntimeError("fixture")
    assert NativeMemoryBackend(module=fake(1, bad)).measure("甲乙", []).status is MemoryBackendStatus.NATIVE_ERROR


def test_native_direct_malformed_rejected():
    native = pytest.importorskip("_cgk_memory_native")

    for case in [
        (["a"], [["b"]] * 65),
        (["\ud800"], []),
        (["𠀀" * 601], []),
        (["a" * 400, "b" * 300], []),
        (["a"], [False]),
        ([False], []),
    ]:
        with pytest.raises((ValueError, UnicodeError, TypeError)):
            native.counts(*case)


def test_overrides_not_replaced(backend, monkeypatch):
    class Custom(LocalNotebook):
        def score(self, q, body, detector):
            return 0.2

    for book in [Custom("unused", lexical_backend=backend), LocalNotebook("unused", lexical_backend=backend)]:
        if type(book) is LocalNotebook:
            monkeypatch.setattr(book, "score", lambda *_: 0.2)
        assert book._rank_notes("甲乙", ["甲乙", "甲丙"], SemanticDetector(None)) == [
            (0.2, "甲乙" if "甲乙" > "甲丙" else "甲丙"), (0.2, "甲丙" if "甲乙" > "甲丙" else "甲乙")
        ]
        assert book.lexical_backend_status is None


def contents(path):
    with sqlite3.connect(path) as db:
        return {table: db.execute(f"SELECT body, at FROM {table} ORDER BY body,at").fetchall()
                for table in ("notes", "observations")}


def test_actual_notebook_entry_copy_and_rollback(backend, tmp_path):
    old_path, new_path = tmp_path / "old.db", tmp_path / "new.db"
    reference = old.LocalNotebook(old_path, automatic=True)
    statements = ["实验草稿讨论模型设计", "数据绘图报告样例", "机器学习笔记", "公司测试计划", "合成记录"]
    for row in statements:
        assert reference.handle("记住:" + row, 0)[0] == "saved"
    assert reference.observe("我最近在学陶笛", 1) == "observed"
    new_path.write_bytes(old_path.read_bytes())
    original_bytes = old_path.read_bytes()
    candidate = LocalNotebook(new_path, automatic=True, lexical_backend=backend)
    control = old.LocalNotebook(old_path, automatic=True)
    for query in ["实验草稿", "绘图报告", "记录项目", "不存在的词", "讨论模型设计"]:
        assert candidate.handle("回忆:" + query, 2) == control.handle("回忆:" + query, 2)
        assert candidate.lexical_backend_status is MemoryBackendStatus.NATIVE
    assert candidate.handle("回忆:实验草稿", 2, private=True) == control.handle("回忆:实验草稿", 2, private=True)
    assert candidate.handle("回忆:账号密码", 2) == control.handle("回忆:账号密码", 2)
    assert contents(old_path) == contents(new_path)
    assert old_path.read_bytes() == original_bytes
    # candidate copy changes and expires entries; old file remains intact
    assert candidate.handle("忘掉:数据绘图", 3)[0] == "deleted"
    assert len(contents(new_path)["notes"]) == len(contents(old_path)["notes"]) - 1
    assert old_path.read_bytes() == original_bytes
    assert old.LocalNotebook(new_path).handle("回忆:不存在的词", 91 * DAY + 1)[0] == "missing"
    assert old_path.read_bytes() == original_bytes


def test_real_relation_facade_recall_calls_native(backend, tmp_path):
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.loop import CGKContext
    from agh_cgk.relation import RelationLayer

    path = tmp_path / "notes.db"
    book = LocalNotebook(path, lexical_backend=backend)
    relation = RelationLayer(CGKContext(clock=FakeClock()), notebook=book)
    relation.converse(user_message="记住:实验草稿模型讨论")
    result = relation.converse(user_message="回忆:实验草稿")
    assert book.lexical_backend_status is MemoryBackendStatus.NATIVE
    assert "实验草稿模型讨论" in result["text"]
