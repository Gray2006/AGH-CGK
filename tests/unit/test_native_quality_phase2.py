"""Local candidate tests: actual native extension, pure-Python fallback and state parity."""
from __future__ import annotations

import importlib.util
import random
import sys
from pathlib import Path
from types import ModuleType

import pytest

from agh_cgk.user_relation.native_quality import NativeQualityBackend, QualityBackendStatus
from agh_cgk.user_relation.quality import DialogueQualityChecker

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "phase8_cgk"
ORIGINAL = ROOT / "quality.py"
spec = importlib.util.spec_from_file_location("_phase2_original_quality", ORIGINAL)
assert spec and spec.loader
old = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = old
spec.loader.exec_module(old)


def fake_module(version, fn):
    mod = ModuleType("test_backend")
    mod.SCHEMA_VERSION = version
    mod.measure = fn
    return mod


@pytest.fixture
def backend():
    _cgk_quality_native = pytest.importorskip("_cgk_quality_native")

    return NativeQualityBackend(module=_cgk_quality_native)


def assert_parity(original, candidate, **kw):
    want = original.check(**kw)
    got = candidate.check(**kw)
    assert got.to_dict() == want.to_dict()
    assert candidate._recent_replies == original._recent_replies
    assert candidate._recent_openers == original._recent_openers


def test_differential_exact_with_native_and_history(backend):
    rng = random.Random(713105)
    alphabet = (
        "甲乙丙丁戊己庚辛壬癸我的你他是吧的了不是我aAiIBb0123456789“”，。！？；：,.!?;:\"'()（）\t\n\r "
        "\x00\x1c\x1d\x1e\x1f\x85\u00a0\u1680\u2000\u2005\u200a"
        "\u2028\u2029\u202f\u205f\u3000ΣσςİIiéß𠀀😀\u200d\ufe0f"
    )
    def sample(n):
        return "".join(rng.choices(alphabet, k=n))

    def random_case(i):
        q = sample(rng.randrange(0, 200))
        r = sample(rng.randrange(0, 300))
        prior = [sample(rng.randrange(0, 200)) for _ in range(rng.randrange(0, 7))]
        if i % 9 == 0:
            prior.append(r)
        return {"query": q, "reply": r, "previous": None if i % 3 == 0 else prior, "remember": i % 5 != 0}

    vectors = [
        {"query": "", "reply": "", "previous": None},
        {"query": "构建为什么失败", "reply": "As an AI, 我不知道", "previous": ["我不知道"]},
        {"query": "AA", "reply": "aa", "previous": ["AA"]},
        {"query": "ΣΣİ\u001c\u3000😀é", "reply": "ΟΣ İ é😀", "previous": ["甲乙", "😀é"]},
        {"query": "𠀀😀\u200d\ufe0f", "reply": "😀😀𠀀", "previous": ["𠀀😀", "", "ignored"]},
        {"query": "甲" * 35 + "乙" * 125, "reply": "甲", "previous": []},
    ] + [random_case(i) for i in range(1000)]
    original = old.DialogueQualityChecker()
    candidate = DialogueQualityChecker(lexical_backend=backend)
    for vector in vectors:
        assert_parity(original, candidate, **vector)
        assert candidate.lexical_backend_status is QualityBackendStatus.NATIVE


def test_default_is_unchanged_no_native_import(monkeypatch):
    import agh_cgk.user_relation.native_quality as module

    def fail(*args):
        raise AssertionError("not opted in")

    monkeypatch.setattr(module, "import_module", fail)
    checker = DialogueQualityChecker()
    assert_parity(old.DialogueQualityChecker(), checker, query="问题", reply="答案")
    assert checker.lexical_backend_status is None


@pytest.mark.parametrize(
    ("mod", "status"),
    [
        (fake_module(2, lambda *_: (0., 0.)), QualityBackendStatus.INVALID_SCHEMA),
        (fake_module(1, lambda *_: (float("nan"), 0.)), QualityBackendStatus.INVALID_RESULT),
        (fake_module(1, lambda *_: (0., 1.1)), QualityBackendStatus.INVALID_RESULT),
        (fake_module(1, lambda *_: [0., 0.]), QualityBackendStatus.INVALID_RESULT),
        (fake_module(1, lambda *_: (False, 0.)), QualityBackendStatus.INVALID_RESULT),
    ],
)
def test_schema_and_invalid_results_fall_back(mod, status):
    checker = DialogueQualityChecker(lexical_backend=NativeQualityBackend(module=mod))
    assert_parity(old.DialogueQualityChecker(), checker, query="甲乙", reply="甲丙", previous=["甲乙"])
    assert checker.lexical_backend_status is status


def test_native_exception_falls_back():
    def error(*args):
        raise RuntimeError("must not be surfaced as part of dialogue")

    checker = DialogueQualityChecker(lexical_backend=NativeQualityBackend(module=fake_module(1, error)))
    assert_parity(old.DialogueQualityChecker(), checker, query="甲乙", reply="甲丙")
    assert checker.lexical_backend_status is QualityBackendStatus.NATIVE_ERROR


def test_missing_extension_falls_back(monkeypatch):
    import agh_cgk.user_relation.native_quality as module

    def absent(*args):
        raise ImportError("missing")

    monkeypatch.setattr(module, "import_module", absent)
    checker = DialogueQualityChecker(lexical_backend=NativeQualityBackend())
    assert_parity(old.DialogueQualityChecker(), checker, query="甲乙", reply="甲乙")
    assert checker.lexical_backend_status is QualityBackendStatus.UNAVAILABLE


def test_surrogate_keeps_existing_behavior(backend):
    checker = DialogueQualityChecker(lexical_backend=backend)
    assert_parity(old.DialogueQualityChecker(), checker, query="\ud800甲", reply="\ud800乙", previous=["\ud800乙"])
    assert checker.lexical_backend_status is QualityBackendStatus.UNSUPPORTED_INPUT


def test_explicit_short_cutoff_has_typed_python_fallback():
    pytest.importorskip("_cgk_quality_native")
    checker = DialogueQualityChecker(lexical_backend=NativeQualityBackend(min_chars=10000))
    assert_parity(old.DialogueQualityChecker(), checker, query="甲乙", reply="甲乙")
    assert checker.lexical_backend_status is QualityBackendStatus.TOO_SMALL


def test_direct_native_rejects_malformed_and_large(backend):
    native = pytest.importorskip("_cgk_quality_native")

    for args in [
        ("a", "a", "a", [""]*4),
        ("a", "a", "a", [False]),
        ("a", "a", "a", ["𠀀"*262145]),
        ("\ud800", "", "", []),
        ("a"*1048577, "", "", []),
    ]:
        with pytest.raises((ValueError, TypeError, UnicodeError)):
            native.measure(*args)
    assert backend.measure("a", "a", [""]*4).status is QualityBackendStatus.NATIVE


def test_actual_relation_entry_uses_native(backend):
    from agh_cgk.adapters.llm import RuleLLM
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.loop import CGKContext
    from agh_cgk.relation import RelationLayer

    contexts = [CGKContext(clock=FakeClock()) for _ in range(2)]
    for context in contexts:
        context.llm = RuleLLM({"构建": "构建在空输入时解析失败，函数返回了 None。"})
    a = RelationLayer(contexts[0])
    b = RelationLayer(contexts[1], lexical_quality_backend=backend)
    for msg in ["构建为什么在空输入时失败", "构建报错时应该先查什么"]:
        before = a.converse(user_message=msg, style="short")
        after = b.converse(user_message=msg, style="short")
        assert after["quality"] == before["quality"]
        assert after["quality_warnings"] == before["quality_warnings"]
        assert b.quality.lexical_backend_status is QualityBackendStatus.NATIVE
    assert a.quality._recent_replies == b.quality._recent_replies


def test_relation_backend_is_local_configuration_across_state_reset(backend, tmp_path):
    from agh_cgk.adapters.llm import RuleLLM
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.loop import CGKContext
    from agh_cgk.relation import RelationLayer
    from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

    ctx = CGKContext(clock=FakeClock())
    ctx.llm = RuleLLM({"构建": "构建时先看错误栈。"})
    relation = RelationLayer(ctx, lexical_quality_backend=backend)
    relation.converse(user_message="构建失败了", style="short")
    state = tmp_path / "fixture.json"
    relation.persist_state(str(state))
    text = state.read_text()
    assert "lexical_quality_backend" not in text and "lexical_backend" not in text
    relation.load_state(str(state))
    assert relation.quality.lexical_backend is backend
    assert relation.quality._recent_replies == []
    ordinary = RelationLayer(CGKContext(clock=FakeClock()))
    ordinary.load_state(str(state))
    assert ordinary.quality.lexical_backend is None
    relation.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    relation.converse(user_message="构建怎么办", style="short")
    assert relation.quality.lexical_backend is backend
    assert relation.quality.lexical_backend_status is QualityBackendStatus.NATIVE
    assert relation.quality._recent_replies == []
