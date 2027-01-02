from hashlib import sha256

import pytest

from agh_cgk.adapters.dsh_next_bridge import PROTOCOL, lookup
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.lexicon import ScopedLexicon, Sense
from agh_cgk.runtime.capacity import Capacity


def kernel(path):
    return CognitiveKernel(
        path,
        principal="alice",
        scope="private",
        total_tokens=1000,
        foreground_tokens=0,
        slots=2,
        capacity=Capacity(memory_bytes=100),
        protected=Capacity(),
        module_demands={n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience")},
    )


def test_readonly_bridge_exact_owner_and_allowlist(tmp_path):
    path = (tmp_path / "kernel").resolve()
    k = kernel(path)
    event = Sense("x", "private", "alice", "纸鹤", "meaning", "先检查笔记", ("学习",), "confirm", 1, 1, True)
    k.record_word(event, authorized=True)
    original = sha256(path.read_bytes()).hexdigest()
    req = {"protocol": PROTOCOL, "term": "纸鹤", "contexts": ["学习"]}
    opts = {"principal": "alice", "scope": "private", "allowed_terms": ("纸鹤",), "owner_consent": True, "now_ms": 2}
    got = lookup(req, path, **opts)
    assert got["state"] == "resolved" and "先检查笔记" in got["text"]
    assert got["term"] == "纸鹤" and got["meaning"] == "先检查笔记" and "纸鹤" in got["text"]
    assert got["model_calls"] == 0 and got["state_written"] is False
    with pytest.raises(PermissionError):
        lookup(req, path, **{**opts, "scope": "shared"})
    with pytest.raises(PermissionError):
        lookup(req, path, **{**opts, "owner_consent": False})
    with pytest.raises(PermissionError):
        lookup({**req, "term": "秘密"}, path, **opts)
    with pytest.raises(PermissionError):
        lookup({**req, "scope": "shared"}, path, **opts)
    ro = ScopedLexicon(path, read_only=True)
    with pytest.raises(PermissionError):
        ro.record(event, consent=True)
    with pytest.raises(PermissionError):
        ro.withdraw("private", "alice", "confirm", consent=True)
    assert sha256(path.read_bytes()).hexdigest() == original
