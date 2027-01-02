from hashlib import sha256

import pytest

from agh_cgk.adapters.dsh_next_context import PROTOCOL, lookup
from agh_cgk.cognitive.affect_memory import AffectObservation, AffectTransition
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.runtime.capacity import Capacity


def test_readonly_current_episode_context_and_neutral_draft(tmp_path):
    path = (tmp_path / "kernel").resolve()
    k = CognitiveKernel(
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
    first = AffectObservation("first", "private", "alice", "person", "src", 1, 1, (("anxiety", 5000),), "listen", True)
    k.record_affect_transition(AffectTransition(first, "work", "presentation"), authorized=True)
    req = {
        "protocol": PROTOCOL,
        "context": "work",
        "episode": "presentation",
        "source_kind": "direct-user",
        "mode": "reply",
        "hidden_context_needed": True,
    }
    options = {
        "principal": "alice",
        "scope": "private",
        "allowed_episodes": (("work", "presentation"), ("home", "presentation")),
        "owner_consent": True,
        "now_ms": 2,
        "max_age_ms": 2,
    }
    original = sha256(path.read_bytes()).hexdigest()
    out = lookup(req, path, **options)
    assert out == {
        "ok": True,
        "protocol": PROTOCOL,
        "backend": "actual-python-cgk-next",
        "suffix": "只回应感受，不给方案。",
        "model_calls": 0,
        "state_written": False,
    }
    for change in (
        {"mode": "draft"},
        {"source_kind": "quote"},
        {"source_kind": "runtime-context"},
        {"hidden_context_needed": False},
    ):
        # Missing database demonstrates skipped path does not even inspect it.
        assert lookup({**req, **change}, tmp_path / "absent", **options)["suffix"] == ""
    assert lookup({**req, "context": "home"}, path, **options)["suffix"] == ""
    assert lookup(req, path, **{**options, "now_ms": 20})["suffix"] == ""
    for change in ({"principal": "bob"}, {"scope": "group"}, {"owner_consent": False}):
        with pytest.raises(PermissionError):
            lookup(req, path, **{**options, **change})
    with pytest.raises(PermissionError):
        lookup({**req, "episode": "unapproved"}, path, **options)
    with pytest.raises(PermissionError):
        lookup({**req, "scope": "group"}, path, **options)
    assert sha256(path.read_bytes()).hexdigest() == original
    k.withdraw_affect_source("src", authorized=True)
    assert lookup(req, path, **options)["suffix"] == ""
