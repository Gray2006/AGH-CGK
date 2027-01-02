from dataclasses import replace

import pytest

from agh_cgk.cognitive.affect_memory import AffectObservation
from agh_cgk.cognitive.decision import Claim, Perspective
from agh_cgk.cognitive.experience import Trial
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.lexicon import Sense
from agh_cgk.cognitive.planner import Step
from agh_cgk.cognitive.world import Fact
from agh_cgk.runtime.budget import BudgetLedger, LeaseConflict
from agh_cgk.runtime.capacity import Capacity


def create(path, principal="alice", scope="private"):
    return CognitiveKernel(
        path,
        principal=principal,
        scope=scope,
        total_tokens=1000,
        foreground_tokens=200,
        slots=3,
        capacity=Capacity(memory_bytes=100, local_slots=2),
        protected=Capacity(),
        module_demands={n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience")},
    )


def test_unified_host_retains_scope_and_laziness(tmp_path):
    p = tmp_path / "kernel"
    k = create(p)
    assert not k.status()["modules"]
    word = Sense("x", "private", "alice", "小岛", "word", "短暂休息", ("工作",), "confirm", 1, 1, True)
    k.record_word(word, authorized=True)
    assert len(k.status()["modules"]) == 1
    assert k.word("小岛", ("工作",), effective_ms=2, known_ms=2, authorized=True).meaning == "短暂休息"
    assert k.budget.snapshot()["remaining_tokens"] == 1000
    with pytest.raises(PermissionError):
        k.record_word(replace(word, speaker="bob"), authorized=True)
    with pytest.raises(PermissionError):
        create(p, principal="bob")
    with pytest.raises(PermissionError):
        create(p, scope="shared")
    assert k.trim()
    assert not k.status()["modules"]
    resumed = create(p)
    assert resumed.word("小岛", ("工作",), effective_ms=2, known_ms=2, authorized=True).model_calls == 0
    resumed.withdraw_word_source("confirm", authorized=True)
    assert resumed.word("小岛", ("工作",), effective_ms=2, known_ms=2, authorized=True).state == "unknown"


def test_unified_world_decision_tasks_learning(tmp_path):
    k = create(tmp_path / "kernel")
    event = AffectObservation("m", "private", "alice", "person", "self", 1, 1, (("joy", 8000),), "celebrate", True)
    k.record_affect(event, authorized=True)
    assert not k.guidance(effective_ms=1, known_ms=1, max_age_ms=1, humor_opt_in=True, no_humor=True, authorized=True)[
        "humor"
    ]
    a = Fact("a", "private", "meeting", "room", "work", "east", "official", 1, 1)
    k.observe_fact(a, authorized=True)
    view = Perspective("host", "东厅", (Claim(a.slot, "east", ("a",)),), 9000, True)
    assert k.recommend((view,), effective_ms=2, known_ms=2, authorized=True)["winner"] == "host"
    k.plan("job", (Step("read"), Step("write", ("read",), "effect")), authorized=True)
    k.dispatch("job", "read", authorized=True)
    k.settle_step("job", "read", success=True, receipt="r1", verified=True, authorized=True)
    assert k.task_status("job", authorized=True)["ready"] == ("write",)
    k.dispatch("job", "write", authorized=True)
    k.mark_step_unknown("job", "write", authorized=True)
    with pytest.raises(LeaseConflict):
        k.dispatch("job", "write", authorized=True)
    k.record_trial(
        Trial("t", "private", "test", "local", "v1", "s", True, "pass", 0, 1),
        authorized=True,
        independently_verified=True,
    )
    assert k.capability("test", "local", "v1", authorized=True)["state"] == "insufficient"
    k.withdraw_fact_source("official", authorized=True)
    assert k.recommend((view,), effective_ms=2, known_ms=2, authorized=True)["state"] == "deferred"


def test_unbound_database_is_not_adopted(tmp_path):
    p = tmp_path / "legacy"
    BudgetLedger(p, total=1000, foreground=200, slots=3)
    with pytest.raises(PermissionError):
        create(p)
