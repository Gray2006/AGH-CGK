"""Autonomous cognition is bounded, independently verified and opt-in."""

import json
from dataclasses import replace

import pytest

from agh_cgk.adapters.llm import MockLLM
from agh_cgk.adapters.retrieval import MockRetriever, RetrievalResult
from agh_cgk.background import SkillStore
from agh_cgk.cognition import DAY, HOUR, AutonomyPolicy, CognitiveKernel, CognitiveStore, ResearchTopic
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


class Model(MockLLM):
    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, system=None, max_tokens=64):
        super().complete(prompt, system=system, max_tokens=max_tokens)
        return next(self.answers, "今天有什么想聊的？随时都可以。")


def sources(topic, claim=None):
    claim = claim or f"{topic} uses independent verification"
    return [
        RetrievalResult(f"local://first/{topic}", "local", f"source one reports {claim} with examples", claim),
        RetrievalResult(
            f"local://second/{topic}", "local", f"source two independently confirms {claim} after testing", claim
        ),
    ]


def make(tmp_path, *, topics=None, provider=None, policy=None, send=None, replay=None, contract=None):
    return CognitiveKernel(
        CognitiveStore(tmp_path / "cognition.sqlite"),
        SkillStore(tmp_path / "skills.sqlite"),
        topics or (ResearchTopic("queue", "queue"),),
        provider or MockRetriever(sources("queue")),
        replay=replay or (lambda c: "verification" in c.artifact),
        contract=contract or (lambda c: len(c.artifact) <= 150),
        policy=policy or AutonomyPolicy(enabled=True),
        send=send,
    )


def context(*answers):
    # Noon UTC, outside default quiet hours; deterministic independent of host timezone.
    from agh_cgk.adapters.agh_adapter import BudgetVector

    return CGKContext(
        clock=FakeClock(20_000 * DAY + 12 * HOUR),
        llm=Model(*answers),
        budget=BudgetVector(compute_units=10000, wall_ms=60000, usd=10),
    )


def test_learning_and_appraisal_with_no_user_turn(tmp_path):
    k = make(tmp_path)
    ctx = context()
    result = k.tick(ctx)
    assert result["status"] == "promoted", result
    assert result["affect"]["turns"] == 2
    assert result["affect"]["state"]["valence"] > 0.3
    k.skill_store.refresh(ctx)
    assert ctx.skills.active("skill:queue").artifact == "queue uses independent verification"
    assert k.store.snapshot()["last_user"] is None
    assert k.tick(ctx)["status"] == "idle_or_cap"


def test_curriculum_and_restart(tmp_path):
    topics = (ResearchTopic("basic", "basic"), ResearchTopic("advanced", "advanced", requires=("basic",)))
    k = make(tmp_path, topics=topics, provider=MockRetriever(sources("basic") + sources("advanced")))
    ctx = context()
    assert k.tick(ctx)["topic"] == "basic"
    restarted = make(tmp_path, topics=topics, provider=MockRetriever(sources("basic") + sources("advanced")))
    assert restarted.tick(ctx)["topic"] == "advanced"
    assert restarted.store.snapshot()["topics"]["basic"]["learned"]
    assert restarted.tick(ctx)["status"] == "idle_or_cap"


def test_default_disabled_and_privacy_do_not_query(tmp_path):
    source = MockRetriever(sources("queue"))
    k = make(tmp_path, provider=source, policy=AutonomyPolicy())
    ctx = context()
    assert k.tick(ctx)["status"] == "disabled_or_private"
    k.policy = replace(k.policy, enabled=True)
    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    k.note_user_activity(ctx)
    assert k.tick(ctx)["status"] == "disabled_or_private"
    assert not source.calls and k.store.snapshot()["last_user"] is None


def test_missing_or_conflicting_evidence_backs_off_and_never_promotes(tmp_path):
    provider = MockRetriever([*sources("queue"), *sources("queue", "queue uses no verification")])
    k = make(tmp_path, provider=provider)
    ctx = context()
    assert k.tick(ctx)["status"] == "unresolved evidence"
    s = k.store.snapshot()["topics"]["queue"]
    assert s["failures"] == 1 and s["due"] == ctx.clock.now_ms() + 2 * DAY
    assert k.tick(ctx)["status"] == "idle_or_cap"
    k.skill_store.refresh(ctx)
    assert ctx.skills.active("skill:queue") is None


def test_independent_gate_rejects_even_first_skill(tmp_path):
    k = make(tmp_path, replay=lambda _: False)
    ctx = context()
    assert k.tick(ctx)["status"] == "rejected"
    k.skill_store.refresh(ctx)
    assert ctx.skills.active("skill:queue") is None


def test_daily_cap_and_clock_reversal(tmp_path):
    ctx = context()
    k = make(
        tmp_path,
        topics=(ResearchTopic("basic", "basic"), ResearchTopic("queue", "queue")),
        provider=MockRetriever(sources("basic") + sources("queue")),
        policy=AutonomyPolicy(enabled=True, research_daily=1),
    )
    assert k.tick(ctx)["status"] == "promoted"
    assert k.tick(ctx)["status"] == "idle_or_cap"
    ctx.clock.advance(-HOUR)
    assert k.tick(ctx)["status"] == "paused_or_clock_reversed"
    ctx.clock.advance(26 * HOUR)
    assert k.tick(ctx)["status"] == "promoted"


def test_update_promotes_new_version_and_rollback_stays_protected(tmp_path):
    provider = MockRetriever(sources("queue"))
    k = make(tmp_path, provider=provider)
    ctx = context()
    assert k.tick(ctx)["status"] == "promoted"
    k.skill_store.refresh(ctx)
    first = ctx.skills.active("skill:queue").version
    provider.corpus = sources("queue", "queue uses stronger independent verification")
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["status"] == "promoted"
    k.skill_store.refresh(ctx)
    second = ctx.skills.active("skill:queue").version
    assert first != second
    for n in range(3):
        k.skill_store.record_outcome("skill:queue", second, sample_id=f"external-{n}", passed=False)
    k.skill_store.refresh(ctx)
    assert ctx.skills.active("skill:queue").version == first
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["status"] != "promoted"


def test_proactive_generation_and_transport_is_opt_in_and_deduped_across_restart(tmp_path):
    sent = []

    def send(key, message):
        sent.append((key, message))
        return True

    p = AutonomyPolicy(enabled=True, outreach_enabled=True, research_daily=0)
    k = make(tmp_path, policy=p, send=send)
    ctx = context("今天过得怎么样？想聊就来聊两句。")
    k.note_user_activity(ctx)
    assert k.tick(ctx)["status"] == "idle_or_cap"
    ctx.clock.advance(2 * HOUR)
    result = k.tick(ctx)
    assert result["status"] == "sent", result
    assert len(sent) == 1 and sent[0][0] == result["id"]
    restart = make(tmp_path, policy=p, send=send)
    ctx.clock.advance(2 * DAY)
    assert restart.tick(ctx)["status"] == "idle_or_cap"
    assert len(sent) == 1
    assert sent[0][1] not in json.dumps(restart.store.snapshot(), ensure_ascii=False)
    assert ctx.store.verify()


def test_research_update_can_prompt_a_topic_invitation(tmp_path):
    sent = []
    k = make(
        tmp_path, policy=AutonomyPolicy(enabled=True, outreach_enabled=True), send=lambda k, m: sent.append(m) or True
    )
    ctx = context("关于 queue，有个新发现可以一起聊聊。你感兴趣的话再看。")
    k.note_user_activity(ctx)
    assert k.tick(ctx)["status"] == "promoted"
    ctx.clock.advance(2 * HOUR)
    out = k.tick(ctx)
    assert out["status"] == "sent" and out["topic"] == "queue"
    assert len(sent) == 1


def test_quiet_hours_fragile_user_pause_and_revocation(tmp_path):
    sent = []
    policy = AutonomyPolicy(enabled=True, outreach_enabled=True, research_daily=0)
    k = make(tmp_path, policy=policy, send=lambda _, message: sent.append(message) or True)
    ctx = context()
    k.note_user_activity(ctx)
    ctx.clock.advance(11 * HOUR)
    assert k.tick(ctx)["status"] == "idle_or_cap"  # 23:00
    ctx.clock.advance(10 * HOUR)
    assert k.tick(ctx, user_state="fragile")["status"] == "idle_or_cap"
    k.pause()
    assert k.tick(ctx)["status"] == "paused_or_clock_reversed"
    k.pause(False)
    k.policy = replace(policy, outreach_enabled=False)
    assert k.tick(ctx)["status"] == "idle_or_cap" and not sent


def test_reject_dependency_language_and_uncertain_transport(tmp_path):
    sent = []
    p = AutonomyPolicy(enabled=True, outreach_enabled=True, research_daily=0)
    k = make(tmp_path, policy=p, send=lambda _, text: sent.append(text) or False)
    ctx = context("你怎么不回我？只有我懂你。", "有空想聊聊最近的兴趣吗？")
    k.note_user_activity(ctx)
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "draft_rejected" and not sent
    ctx.clock.advance(DAY)
    k.note_user_activity(ctx)
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "delivery_unconfirmed"
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["status"] == "idle_or_cap" and len(sent) == 1


def test_new_user_turn_cancels_pending_generated_outreach(tmp_path):
    sent = []
    k = make(
        tmp_path,
        policy=AutonomyPolicy(enabled=True, outreach_enabled=True, research_daily=0),
        send=lambda _, m: sent.append(m) or True,
    )
    ctx = context()

    class Interrupt(Model):
        def complete(self, prompt, **kwargs):
            ctx.clock.advance(1)
            k.note_user_activity(ctx)
            return super().complete(prompt, **kwargs)

    ctx.llm = Interrupt("想聊聊今天吗？")
    k.note_user_activity(ctx)
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "revoked_before_send" and not sent


def test_idle_affect_decays_and_does_not_infer_loneliness(tmp_path):
    k = make(tmp_path, policy=AutonomyPolicy(enabled=True, research_daily=1, revisit_ms=7 * DAY))
    ctx = context()
    result = k.tick(ctx)
    before = result["affect"]["state"]["valence"]
    ctx.clock.advance(12 * HOUR)
    assert k.tick(ctx)["action"] == "idle"
    now = k.store.snapshot()["affect"]["state"]["valence"]
    assert 0.1 < now < before


def test_catalog_validation_and_relation_attachment(tmp_path):
    with pytest.raises(ValueError):
        make(
            tmp_path,
            topics=(ResearchTopic("aa", "alpha", requires=("bb",)), ResearchTopic("bb", "beta", requires=("aa",))),
        )
    ctx = context()
    k = make(tmp_path)
    layer = RelationLayer(ctx, cognitive_kernel=k, skill_store=k.skill_store)
    assert layer.autonomous_tick()["status"] == "promoted"
    layer.converse(user_message="今天我有一个好消息。", reply_text="愿意分享吗？")
    assert k.store.snapshot()["last_user"] == ctx.clock.now_ms()


def test_role_repair_and_empty_method_promise(tmp_path):
    ctx = context(
        "我们都是人，我也经历过类似的情况。",
        "准备了这么久，结果确实不容易接受。",
        "我会提供一个准备方法。",
        "先练一次一分钟的开场，录下来再听。",
    )
    layer = RelationLayer(ctx)
    out = layer.converse(user_message="面试没通过，我很失落。", learn_unknown=False)
    assert out["revision"] == "role_repaired" and "我们都是人" not in out["text"]
    out = layer.converse(user_message="直接给我一个准备方法。", learn_unknown=False)
    assert out["revision"] == "wording_repaired" and "录下来" in out["text"]


def test_role_unresolved_never_delivered_and_attributed_as_problem():
    layer = RelationLayer(context("我也经历过。", "我们都是人。"))
    out = layer.converse(user_message="面试没通过，我很失落。", learn_unknown=False)
    assert out["revision"] == "role_unresolved" and "我们都是人" not in out["text"]
    assert out["evaluation"]["problem_turns"] == 1


def test_audit_bundle_records_signed_research_and_host_budget(tmp_path):
    from agh_cgk.events.models import CognitiveEvent
    from agh_cgk.events.signing import verify_event

    k = make(tmp_path)
    ctx = context()
    result = k.tick(ctx)
    assert result["status"] == "promoted"
    assert ctx.adapter.spent("exploration").compute_units > 0
    assert k.research_audits()[0]["id"] == result["id"]
    audit = k.research_audit(result["id"])
    assert len(audit["events"]) > 0 and audit["anchors"]
    for event in audit["events"]:
        verify_event(CognitiveEvent.model_validate(event), ctx.ring)
    assert any(e["event_type"] == "skill.promoted" for e in audit["events"])


def test_host_budget_denies_background_provider_before_dispatch(tmp_path):
    from agh_cgk.adapters.agh_adapter import BudgetVector

    provider = MockRetriever(sources("queue"))
    k = make(tmp_path, provider=provider)
    ctx = CGKContext(budget=BudgetVector(compute_units=1, wall_ms=10, usd=0))
    assert k.tick(ctx)["status"] == "budget_denied"
    assert not provider.calls


def test_cache_returns_independent_skill_graphs_and_still_restores_local_mutations(tmp_path):
    k = make(tmp_path)
    one, two = context(), context()
    assert k.tick(one)["status"] == "promoted"
    k.skill_store.refresh(one)
    cached = k.skill_store._snapshot_cache
    k.skill_store.refresh(two)
    assert k.skill_store._snapshot_cache is cached
    one.skills.active("skill:queue").artifact = "local mutation"
    assert two.skills.active("skill:queue").artifact != "local mutation"
    k.skill_store.refresh(one)
    assert one.skills.active("skill:queue").artifact == two.skills.active("skill:queue").artifact
    assert k.skill_store.active_keys() == {"skill:queue"}


def test_public_feed_exact_catalog_and_fail_closed(tmp_path):
    from agh_cgk.retrieval.real_sources.catalog_feed import PublicCorpusRetriever

    path = tmp_path / "feed.jsonl"
    data = [
        {
            "topic": "queue",
            "uri": "https://example.com/a",
            "content": "A report verifies the queue",
            "claim": "queue verification",
            "license": "cc0",
        },
        {
            "topic": "other",
            "uri": "https://example.com/b",
            "content": "Other material",
            "claim": "other",
            "license": "cc0",
        },
    ]
    path.write_text("\n".join(json.dumps(row) for row in data), encoding="utf-8")
    feed = PublicCorpusRetriever(files=(path,))
    assert len(feed.search("queue")) == 1 and not feed.search("verification")
    data[0].pop("license")
    path.write_text("\n".join(json.dumps(row) for row in data), encoding="utf-8")
    with pytest.raises(ValueError):
        feed.search("queue")
    with pytest.raises(ValueError):
        PublicCorpusRetriever(urls=("http://example.com/feed",))


def test_compact_prompt_keeps_normal_answer_and_one_call():
    q = "解释一下为什么代码报错。"
    a = "这个变量还没有定义。"
    normal = RelationLayer(context(a))
    legacy = RelationLayer(context(a), compact_prompt=False)
    first = normal.converse(user_message=q, learn_unknown=False)
    second = legacy.converse(user_message=q, learn_unknown=False)
    assert first["text"] == second["text"] and first["llm_calls"] == second["llm_calls"] == 1
    assert "内在状态" in normal.ctx.llm.calls[0]["system"]
    assert len(normal.ctx.llm.calls[0]["system"]) < len(legacy.ctx.llm.calls[0]["system"])
    assert normal.expression_evaluation()["model_calls"] == 1


def test_optional_retries_can_be_disabled_but_critical_role_repair_still_runs():
    ctx = context(
        "我理解你的感受。", "我体会得到你的心情。", "我也经历过类似的情况。", "准备了很久，确实需要一点时间消化。"
    )
    layer = RelationLayer(ctx, optional_revision_limit=0)
    layer.converse(user_message="面试没通过，我很失落。", learn_unknown=False)
    out = layer.converse(user_message="我又有点委屈。", learn_unknown=False)
    assert out["llm_calls"] == 1
    out = layer.converse(user_message="工作也很不顺，我很难过。", learn_unknown=False)
    assert out["llm_calls"] == 2 and out["revision"] == "role_repaired"
    assert layer.expression_evaluation()["extra_model_calls"] == 1


def test_special_emotional_nuances_are_local_and_respect_negation():
    from agh_cgk.user_relation.expression import nuance_context

    assert "补救" in nuance_context("我很后悔，也很自责。")
    assert "不过度吹捧" in nuance_context("我为自己感到自豪。")
    assert not nuance_context("我不后悔。")
    assert not nuance_context("朋友很感激。")


def test_literal_repetition_without_any_model_and_followup_context():
    chat = RelationLayer(CGKContext())
    result = chat.converse(user_message="请原样重复：明天上午9点开会。")
    assert result["text"] == "明天上午9点开会。" and result["llm_calls"] == 0
    chat = RelationLayer(context("可以先做模拟练习。"), focused_context=True)
    chat.converse(user_message="明天面试，我有点担心。", reply_text="先说说哪里让你担心。")
    chat.converse(user_message="这次直接给我一个准备方法。", learn_unknown=False)
    assert "明天面试" in chat.ctx.llm.calls[-1]["prompt"]


def test_deepseek_style_first_person_interview_role_confusion():
    from agh_cgk.user_relation.quality import role_confusion

    assert role_confusion("我昨天面试没通过，很失落。先听我说就好。", "您好，我昨天面试也未能通过，感到非常失落。")
    assert not role_confusion("帮我写一句面试失败后的自述", "我昨天面试也未能通过，感到非常失落。")
    chat = RelationLayer(context("您好，我昨天面试也未能通过，感到非常失落。", "准备了那么久，没通过确实不容易接受。"))
    out = chat.converse(user_message="我昨天面试没通过，很失落。先听我说就好。", learn_unknown=False)
    assert out["revision"] == "role_repaired"


def test_suspended_ancestor_blocks_indirect_research_after_restart(tmp_path):
    topics = (
        ResearchTopic("basic", "basic"),
        ResearchTopic("middle", "middle", requires=("basic",)),
        ResearchTopic("advanced", "advanced", requires=("middle",)),
    )
    k = make(tmp_path, topics=topics, provider=MockRetriever(sources("basic") + sources("middle")))
    ctx = context()
    assert k.tick(ctx)["topic"] == "basic"
    assert k.tick(ctx)["topic"] == "middle"
    assert k._active_topics() == {"basic", "middle"}
    with k.skill_store.edit() as loop:
        loop.ctx.skills.get("skill:basic").pending_recheck = True
    k = make(tmp_path, topics=topics)
    assert k._active_topics() == set()
    assert k._select(k.store.snapshot(), ctx.clock.now_ms(), {"middle"}) is None
    assert k._research_cycle(topics[-1], ctx, {}) == "suspended"
