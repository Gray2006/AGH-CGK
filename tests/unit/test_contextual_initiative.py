"""Contextual proactive dialogue: consented event memory and functional affect drive selection locally."""

import hashlib
import json
import sqlite3
from dataclasses import replace

import pytest
from test_cognitive_kernel import Model, context, make

from agh_cgk.cognition import _NEW_FIELDS, DAY, HOUR, AutonomyPolicy, CognitiveStore, _initial
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.initiative import infer_event, valid_events
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


def policy(**kwargs):
    p = AutonomyPolicy(
        enabled=True, outreach_enabled=True, research_daily=0, contextual_outreach=True, affect_outreach=True
    )
    return replace(p, **kwargs)


def test_automatic_event_from_relation_and_followup_after_due(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(), send=lambda key, body: sent.append(body) or True)
    ctx = context("上次你提过面试，最近安排得怎么样？有空再聊。")
    chat = RelationLayer(ctx, cognitive_kernel=k)
    chat.converse(user_message="我明天要面试，有点准备不充分。", reply_text="先看看准备重点。")
    s = k.store.snapshot()
    assert len(s["recent_events"]) == 1 and s["recent_events"][0]["category"] == "interview"
    assert "准备不充分" not in json.dumps(s, ensure_ascii=False)
    ctx.clock.advance(2 * HOUR)
    assert chat.autonomous_tick()["status"] == "idle_or_cap"  # due tomorrow evening, no generic timer
    ctx.clock.advance(28 * HOUR)
    out = chat.autonomous_tick()
    assert out["status"] == "sent" and out["motivation"] == "recent_event", out
    assert len(sent) == 1 and "面试" in sent[0]
    assert any("面试" in call["prompt"] for call in ctx.llm.calls) and len(ctx.llm.calls) == 1
    reopened = make(tmp_path, policy=policy(), send=lambda key, body: sent.append(body) or True)
    ctx.clock.advance(DAY)
    reopened.note_user_activity(ctx, "今天我有点忙。")
    ctx.clock.advance(2 * HOUR)
    assert reopened.tick(ctx)["status"] == "idle_or_cap" and len(sent) == 1


def test_confirmed_public_update_without_skill_or_user_raw_text(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(), send=lambda _, body: sent.append(body) or True)
    ctx = context("关于 queue 的新动态，想有空一起聊聊吗？")
    k.note_user_activity(ctx)
    assert k.note_public_update(ctx, topic_key="queue", source_ref="https://public.example/feed/17")
    snapshot = k.store.snapshot()
    assert "public.example" not in json.dumps(snapshot)
    assert snapshot["recent_events"][0]["source_digest"]
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["motivation"] == "recent_event"
    assert len(sent) == 1
    with pytest.raises(ValueError):
        k.note_public_update(ctx, topic_key="not_authorized", source_ref="source")


def test_internal_curiosity_independent_of_research_progress(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(contextual_outreach=False), send=lambda _, body: sent.append(body) or True)
    ctx = context("关于 queue 我有个问题想和你讨论，有空聊聊吗？")
    k.note_user_activity(ctx)
    assert k.tick(ctx)["status"] == "idle_or_cap"
    assert k.note_internal_event(ctx, signal="curiosity", topic_key="queue")
    assert not k.store.snapshot()["latest_update"]
    ctx.clock.advance(2 * HOUR)
    result = k.tick(ctx)
    assert result["motivation"] == "curiosity" and result["status"] == "sent", result
    assert len(sent) == 1
    assert "功能性好奇" in ctx.llm.calls[-1]["prompt"]
    restarted = make(tmp_path, policy=policy(contextual_outreach=False), send=lambda _, body: sent.append(body) or True)
    ctx.clock.advance(2 * DAY)
    restarted.note_user_activity(ctx)
    ctx.clock.advance(2 * HOUR)
    assert restarted.tick(ctx)["status"] == "idle_or_cap" and len(sent) == 1


def test_internal_positive_motivation_not_idle_timer(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(contextual_outreach=False), send=lambda _, body: sent.append(body) or True)
    ctx = context("刚想到 queue 这个话题，有空想一起聊聊吗？")
    k.note_user_activity(ctx)
    k.note_internal_event(ctx, signal="progress", topic_key="queue")
    ctx.clock.advance(2 * HOUR)
    out = k.tick(ctx)
    assert out["status"] == "sent" and out["motivation"] == "positive_interest", out
    assert len(sent) == 1


def test_event_competes_with_research_and_affect_without_extra_model_calls(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(research_daily=1), send=lambda _, body: sent.append(body) or True)
    ctx = context("上次提过项目，有空的话可以聊聊进展吗？")
    k.note_user_activity(ctx, "我最近正在做一个项目。")
    k.note_internal_event(ctx, signal="progress", topic_key="queue")
    ctx.clock.advance(6 * HOUR)
    out = k.tick(ctx)
    assert out["motivation"] == "recent_event" and out["status"] == "sent"
    assert len(ctx.llm.calls) == 1 and not k.retriever.calls
    next_tick = k.tick(ctx)
    assert next_tick["action"] == "research"


def test_sensitive_and_uncertain_events_not_recorded(tmp_path):
    k = make(tmp_path, policy=policy())
    ctx = context()
    for msg in (
        "我朋友明天面试。",
        "我今天要做手术。",
        "我没有面试。",
        "我引用“我明天面试”。",
        "我明天有考试和面试。",
        "我今天银行卡余额有1234567。",
    ):
        k.note_user_activity(ctx, msg)
    assert not k.store.snapshot()["recent_events"]
    k.note_user_activity(ctx, "我刚面试完。")
    assert len(k.store.snapshot()["recent_events"]) == 1


def test_event_memory_optin_privacy_and_control(tmp_path):
    k = make(tmp_path, policy=policy(contextual_outreach=False, affect_outreach=False))
    ctx = context()
    k.note_user_activity(ctx, "我明天要面试。")
    assert not k.store.snapshot()["recent_events"]
    k.policy = policy()
    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    k.note_user_activity(ctx, "我明天要面试。")
    assert not k.store.snapshot()["recent_events"]
    assert not k.note_internal_event(ctx, signal="curiosity", topic_key="queue")
    ctx.privacy = PrivacyPolicy(AuditMode.BALANCED)
    k.note_user_activity(ctx, "我明天要面试。")
    k.note_user_activity(ctx, "别再问面试。")
    k.note_user_activity(ctx, "我下周又要面试。")
    assert not k.store.snapshot()["recent_events"] and k.store.snapshot()["muted_events"] == ["interview"]
    k.note_user_activity(ctx, "以后别主动发消息。")
    assert k.store.snapshot()["outreach_revoked"]
    assert not k.note_internal_event(ctx, signal="curiosity", topic_key="queue")
    k.set_outreach_consent(True)
    assert not k.store.snapshot()["outreach_revoked"]


def test_repeated_event_and_change_of_phase_coalesce(tmp_path):
    k = make(tmp_path, policy=policy())
    ctx = context()
    k.note_user_activity(ctx, "我明天又要面试。")
    first = k.store.snapshot()["recent_events"][0]
    ctx.clock.advance(1000)
    k.note_user_activity(ctx, "我明天又要面试。")
    assert k.store.snapshot()["recent_events"][0]["id"] == first["id"]
    k.note_user_activity(ctx, "我刚面试完。")
    event = k.store.snapshot()["recent_events"][0]
    assert event["id"] == first["id"] and event["phase"] == "recent"
    k.forget_recent_events()
    assert not k.store.snapshot()["recent_events"]


def test_fabricated_event_outcome_is_rejected_no_repeat(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(), send=lambda _, body: sent.append(body) or True)
    ctx = context("恭喜你面试通过了！有空聊聊吗？")
    k.note_user_activity(ctx, "我刚面试完。")
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "draft_rejected" and not sent
    ctx.clock.advance(DAY)
    k.note_user_activity(ctx, "我今天想喝水。")
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "idle_or_cap"


def test_pause_forget_during_generation_cancels_pending(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(), send=lambda _, body: sent.append(body) or True)
    ctx = context()

    class Revoke(Model):
        def complete(self, prompt, **kwargs):
            k.forget_recent_events()
            return "最近面试怎么样？有空再聊。"

    ctx.llm = Revoke()
    k.note_user_activity(ctx, "我刚面试完。")
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "revoked_before_send" and not sent


def test_activity_same_millisecond_revokes_during_generation(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(), send=lambda _, body: sent.append(body) or True)
    ctx = context()

    class Interrupt(Model):
        def complete(self, prompt, **kwargs):
            # Even without advancing the clock, an explicit control must take effect.
            k.note_user_activity(ctx, "别再问面试。")
            return "面试怎么样？有空再聊。"

    ctx.llm = Interrupt()
    k.note_user_activity(ctx, "我刚面试完。")
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "revoked_before_send" and not sent


def test_quiet_fragile_and_expired_events_no_send(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(), send=lambda _, body: sent.append(body) or True)
    ctx = context()
    k.note_user_activity(ctx, "我刚面试完。")
    ctx.clock.advance(11 * HOUR)
    assert k.tick(ctx)["status"] == "idle_or_cap"
    ctx.clock.advance(10 * HOUR)
    assert k.tick(ctx, user_state="fragile")["status"] == "idle_or_cap"
    ctx.clock.advance(3 * DAY)
    assert k.tick(ctx)["status"] == "idle_or_cap" and not sent


def test_v012_schema_migrates_without_losing_pacing(tmp_path):
    store = CognitiveStore(tmp_path / "cognition.sqlite")
    old = {key: value for key, value in _initial().items() if key not in _NEW_FIELDS}
    old["schema"] = 1
    old["last_user"] = old["last_outreach_user"] = 100
    old["outreach_times"] = [100]
    body = json.dumps(old, ensure_ascii=False)
    with sqlite3.connect(store.path) as db:
        db.execute("INSERT INTO cognition VALUES(1,?,?)", (body, hashlib.sha256(body.encode()).hexdigest()))
    s = store.snapshot()
    assert s["schema"] == 2 and s["last_user"] == s["last_outreach_user"] == 100
    assert s["outreach_times"] == [100] and not s["recent_events"] and valid_events(s)


def test_event_inference_coarse_relative_dates_and_no_unknown_topics():
    assert infer_event("我明天要面试。", 100 * DAY + 12 * HOUR, 0)["due"] == 101 * DAY + 18 * HOUR
    assert infer_event("我终于完成了这个项目！", 100 * DAY, 0)["phase"] == "milestone"
    assert infer_event("我昨天吃了一个苹果。", 100 * DAY, 0) is None


def test_private_optout_is_control_only_not_new_event(tmp_path):
    k = make(tmp_path, policy=policy())
    ctx = context()
    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    k.note_user_activity(ctx, "不要再主动给我发消息。")
    s = k.store.snapshot()
    assert s["outreach_revoked"] and s["last_user"] is None and not s["recent_events"]


def test_topic_permission_can_be_explicitly_restored(tmp_path):
    k = make(tmp_path, policy=policy())
    ctx = context()
    k.note_user_activity(ctx, "不要再问面试。")
    assert "interview" in k.store.snapshot()["muted_events"]
    k.set_event_followup("interview", True)
    k.note_user_activity(ctx, "我明天要面试。")
    assert k.store.snapshot()["recent_events"][0]["category"] == "interview"


def test_custom_host_event_catalog_and_mute(tmp_path):
    from agh_cgk.cognition import CognitiveKernel

    base = make(tmp_path, policy=policy())
    sent = []
    k = CognitiveKernel(
        base.store,
        base.skill_store,
        tuple(base.topics.values()),
        base.retriever,
        replay=base.replay,
        contract=base.contract,
        policy=policy(),
        event_catalog={"host_music": "音乐练习"},
        send=lambda _, body: sent.append(body) or True,
    )
    ctx = context("前面提过音乐练习，最近进展怎么样？")
    k.note_user_activity(ctx)
    assert k.note_recent_event(ctx, category="host_music", phase="open", due_ms=ctx.clock.now_ms())
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "sent"
    assert len(sent) == 1 and "音乐练习" in sent[0]
    k.note_user_activity(ctx, "别再问音乐练习。")
    assert k.store.snapshot()["muted_events"] == ["host_music"]
    assert k.note_recent_event(ctx, category="host_music", phase="recent") is None


def test_scaffold_extraction_is_local_and_rejects_multiple_alternatives(tmp_path):
    from agh_cgk.cognition import _invitation_body

    assert (
        _invitation_body("以下是一句聊天邀请：\n“最近面试怎么样？有空再聊。”\n希望这有助于促进对话！")
        == "最近面试怎么样？有空再聊。"
    )
    assert not _invitation_body("以下是两句：\n“最近面试怎样？”\n“有空再聊面试？”")
    assert not _invitation_body("当然可以。以下是一句聊天邀请：最近面试怎么样？")
    assert not _invitation_body("你们最近面试怎么样？")


def test_distress_snoozes_outreach_without_persisting_message(tmp_path):
    sent = []
    k = make(tmp_path, policy=policy(), send=lambda _, body: sent.append(body) or True)
    ctx = context()
    k.note_user_activity(ctx, "我刚面试完。")
    k.note_user_activity(ctx, "我撑不住了。")
    assert k.store.snapshot()["outreach_snooze_until"] == ctx.clock.now_ms() + DAY
    assert "撑不住" not in json.dumps(k.store.snapshot(), ensure_ascii=False)
    ctx.clock.advance(2 * HOUR)
    assert k.tick(ctx)["status"] == "idle_or_cap" and not sent
    assert not ctx.llm.calls


def test_autonomous_research_uncertainty_can_itself_select_curiosity(tmp_path):
    from agh_cgk.adapters.retrieval import MockRetriever

    sent = []
    k = make(
        tmp_path,
        provider=MockRetriever([]),
        policy=policy(contextual_outreach=False, research_daily=1),
        send=lambda _, body: sent.append(body) or True,
    )
    ctx = context("想聊聊 queue 吗？")
    k.note_user_activity(ctx)
    assert k.tick(ctx)["status"] == "no evidence"
    assert not ctx.llm.calls and not k.store.snapshot()["latest_update"]
    ctx.clock.advance(2 * HOUR)
    out = k.tick(ctx)
    assert out["motivation"] == "curiosity" and out["status"] == "sent", out
    assert len(sent) == 1 and len(ctx.llm.calls) == 1


def test_repeated_model_phrase_and_unsupported_identity_rejected():
    from agh_cgk.cognition import _invitation_body

    assert not _invitation_body("你好！我是认知架构的忠实忠实忠实忠实忠实。你有什么想聊的？")
    assert not _invitation_body("认知架构认知架构认知架构，你有什么看法？")
    assert _invitation_body("最近对认知架构挺感兴趣的，有空聊聊吗？")
