"""Regression gates for evidence-backed learning and conversational accuracy."""

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import RuleLLM
from agh_cgk.adapters.retrieval import RetrievalResult
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.relation import RelationLayer
from agh_cgk.skills import SkillRejected
from agh_cgk.user_relation.adaptation import Preferences, mode_for
from agh_cgk.user_relation.curiosity import GapDetector, may_explore
from agh_cgk.user_relation.emotion import infer_appraisal, infer_emotion_cues

CLAIM = "A queue removes elements in first-in first-out order"


def context(**kwargs):
    return CGKContext(clock=FakeClock(), budget=BudgetVector(compute_units=10000, wall_ms=60000, usd=10), **kwargs)


def learning(**kwargs):
    loop = LearningLoop(context(**kwargs))
    loop.retriever.add(RetrievalResult("mock://kb/queue", "mock-web", CLAIM, CLAIM))
    return loop


def test_generic_learning_repeated_no_demo_facts():
    loop = learning()
    for _ in range(2):
        result = loop.run_learning_cycle(question="How does a queue work?", query="queue", claim=CLAIM)
        assert result["ok"] and result["memory_retrieved"]
        assert not result["skill_v1"]["promoted"]
        assert loop.ctx.memory.verify(result["memory_id"]).content == CLAIM
    assert loop.ctx.store.verify()
    assert len(loop.ctx.memory._entries) == 2
    assert len(loop.retriever.corpus) == 1


@pytest.mark.parametrize("claim", [None, "A queue removes elements in last-in first-out order"])
def test_generic_learning_abandons_unverified_claim(claim):
    loop = learning()
    result = loop.run_learning_cycle(question="How does a queue work?", query="queue", claim=claim)
    assert not result["ok"]
    assert not loop.ctx.memory._entries and not loop.ctx.skills._skills


def test_model_veto_prevents_memory_write():
    loop = learning(llm=RuleLLM({"Question:": "REFUTED: not enough evidence"}))
    result = loop.run_learning_cycle(question="How does a queue work?", query="queue", claim=CLAIM, use_llm=True)
    assert result["stage"] == "verification" and not result["ok"]
    assert not loop.ctx.memory._entries


def test_registered_verifier_cannot_be_overridden():
    loop = learning()
    loop.ctx.skills.replay_checker = lambda candidate: False
    result = loop.learn_skill(
        question_id="q",
        skill_id="s",
        version="1",
        artifact="Evidence-backed guidance varies naturally.",
        replay_ok=True,
        contract_ok=True,
    )
    assert not result["promoted"] and not result["checks"]["replay"]


def test_rollback_cannot_activate_a_rejected_candidate():
    loop = learning()
    assert loop.learn_skill(question_id="q", skill_id="s", version="1", artifact="Explain the queue with examples.")[
        "promoted"
    ]
    assert not loop.learn_skill(
        question_id="q", skill_id="s", version="bad", artifact="Bad candidate.", replay_ok=False
    )["promoted"]
    with pytest.raises(SkillRejected):
        loop.rollback_skill("s", reason="test", to_version="bad")
    assert loop.ctx.skills.active("s").version == "1"


def test_search_provider_failure_releases_reservation():
    class BrokenRetriever:
        def search(self, *args, **kwargs):
            raise OSError("provider unavailable")

    loop = LearningLoop(context(), retriever=BrokenRetriever())
    result = loop.run_learning_cycle(question="Queue?", query="queue", claim=CLAIM)
    assert not result["ok"] and result["search"]["reason"] == "retrieval_failed"
    assert loop.ctx.adapter.diagnostics()["reserved"]["exploration"]["compute_units"] == 0


def test_provider_type_error_is_not_retried():
    class BrokenModel:
        calls = 0

        def complete(self, prompt, *, max_tokens, system=None):
            self.calls += 1
            raise TypeError("provider internal error")

    model = BrokenModel()
    ctx = context(llm=model)
    with pytest.raises(TypeError):
        ctx.call_llm("test", idempotency_key="one")
    assert model.calls == 1
    assert ctx.adapter.diagnostics()["reserved"]["execution"]["compute_units"] == 0


@pytest.mark.parametrize(
    "draft, candidate",
    [
        ("周一上午在上海开会。", "周五下午在北京开会。"),
        ("运费20元。", "运费20美元。"),
        ("今天照常营业。", "今天暂停营业。"),
    ],
)
def test_factual_revision_retains_original(draft, candidate):
    relation = RelationLayer(context())
    assert not relation._better_revision("具体安排是什么？", draft, candidate)


@pytest.mark.parametrize(
    "message",
    [
        "我不希望你自动联网查阅情绪颗粒度",
        "请勿访问网络解释心流",
        "Please do not browse the web; what is cognitive dissonance?",
        "offline only: what is cognitive dissonance?",
    ],
)
def test_explicit_offline_request_blocks_lookup(message):
    relation = RelationLayer(context())
    assert not may_explore(message)
    assert relation.curious_lookup(query=message)["skipped"]


def test_preferences_and_current_request():
    prefs = Preferences()
    prefs.observe("以后不要太简短，详细解释一下")
    prefs.observe("以后别太直接，温柔一点")
    assert prefs.length == "full" and not prefs.direct
    prefs.observe("我说的没电就是好累")
    assert prefs.interpret("今天没电了") == "今天好累了"
    assert prefs.interpret("我的手机没电了") == "我的手机没电了"
    message = "刚才只想吐槽，现在帮我想办法"
    assert mode_for(message, infer_appraisal(message)) == "help"


def test_emotional_cues_can_coexist_and_english_terms_are_preserved():
    assert set(infer_emotion_cues("既开心又紧张")) == {"joy", "anxiety"}
    assert not infer_emotion_cues("我没有生气")
    assert infer_emotion_cues("我很生气") == ("anger",)
    assert GapDetector().detect("What is cognitive dissonance?")[0].term == "cognitive dissonance"


def test_fact_feedback_does_not_change_voice_warmth():
    relation = RelationLayer(context())
    reply = relation.converse(user_message="什么时间", reply_text="周一")
    before = relation.voice.profile.warmth
    relation.feedback(reply["response_id"], "corrected", note="事实错误，会议日期不是周一")
    assert relation.voice.profile.warmth == before


def test_mock_cycle_can_be_repeated():
    loop = LearningLoop(context())
    assert loop.run_mock_learning_cycle()["ok"]
    assert loop.run_mock_learning_cycle()["ok"]
    assert loop.ctx.store.verify()
