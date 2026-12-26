"""AGH-CGK 93f580c 离线行为验收。仅使用合成消息、固定回复、内存账本和本地模拟接口。

安装项目与开发依赖后运行 python -m pytest -q tests/unit/test_agh_cgk_review.py
C 组是对照，其他组是建议的验收标准，旧版预期会有失败。
直接运行 python tests/unit/test_agh_cgk_review.py 可查看关键观测、长对话开销和耗时分布。
"""

from __future__ import annotations

import contextlib
import cProfile
import json
import pstats
from statistics import median
from time import perf_counter

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM, RuleLLM
from agh_cgk.adapters.llm_real import RealLLM
from agh_cgk.adapters.retrieval import RetrievalResult
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.memory.store import MemoryRejected
from agh_cgk.relation import RelationLayer
from agh_cgk.retrieval.real_sources.sources import LocalCorpusRetriever
from agh_cgk.retrieval.real_sources.web_lookup import WebSearchLookup
from agh_cgk.skills.graph import SkillRejected
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


class Script(MockLLM):
    """固定模型输出，只检查框架的判断和后处理。"""

    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, max_tokens, system=None):
        super().complete(prompt, max_tokens=max_tokens, system=system)
        answer = next(self.answers)
        if isinstance(answer, Exception):
            raise answer
        return answer


def context(llm=None):
    return CGKContext(
        clock=FakeClock(),
        budget=BudgetVector(compute_units=100000, wall_ms=300000, usd=10),
        llm=llm,
    )


def chat(*answers):
    return RelationLayer(context(Script(*answers)))


def local(r, msg, reply="我听着。"):
    return r.converse(user_message=msg, reply_text=reply)


def fake_web(r, calls):
    def transport(url, timeout_s):
        calls.append(url)
        return {"extract": "这是一条仅用于离线测试的词义。"}

    r.curiosity.lookup = WebSearchLookup(allowed_terms=frozenset({"心流"}), transport=transport, timeout_s=2)


def test_c01_reference_and_cache():
    r = chat("可能是心流。", "专注是其中一部分。")
    a = r.converse(user_message="写代码太投入，忘了时间。")
    b = r.converse(user_message="心流是什么？", retry_repetition=False)
    assert a["curiosity_questions"][0]["status"] == "learned"
    assert not b["curiosity_questions"]
    assert a["references"] == b["references"] and a["references"][0]["term"] == "心流"
    assert r.ctx.store.verify() and r.ctx.store.check_recorded_digests() == []


def test_c02_simple_lookup_opt_out():
    r, calls = chat(), []
    fake_web(r, calls)
    local(r, "不要联网，心流是什么？")
    assert not calls


def test_c03_preference_persists_and_undo_works(tmp_path):
    path = tmp_path / "one.json"
    r = chat()
    local(r, "以后请简短点。")
    r.persist_state(path)
    other = chat()
    other.load_state(path)
    assert other.dialogue.prefs.length == "short"
    assert other.rollback_learning() and other.dialogue.prefs.length == "normal"


def test_c04_style_cleanup_respects_code():
    r = chat()
    assert local(r, "聊聊", "我理解你的感受。你说，我听着。你看这样行不行？")["text"] == "你说，我听着。"
    code = "def hello():\n    return 42"
    assert local(r, "给个示例", code)["text"] == code


def test_c05_explicit_feedback_deduplicated():
    r = chat()
    rid = local(r, "你好")["response_id"]
    r.feedback(rid, "liked")
    v = r.dialogue.version
    assert r.feedback(rid, "liked")["duplicate"] and r.dialogue.version == v


def test_c06_strategy_change_across_turns():
    r = chat()
    assert local(r, "我刚被裁，只想吐槽。")["strategy"].startswith("listen.")
    assert local(r, "简历怎么改？", "先梳理项目。")["strategy"].startswith("help.")


def test_c07_numerical_change_rejected():
    draft = "运费是 20 元。"
    r = chat(draft, draft, "这笔运费需要支付 60 元。")
    r.converse(user_message="这笔运费多少钱？")
    out = r.converse(user_message="这笔运费多少钱？")
    assert out["text"] == draft and out["revision"] == "kept_original"


def test_c08_negative_cache():
    r, calls = chat(), []
    r.curiosity.lookup = lambda term: calls.append(term) or []
    for i in range(5):
        local(r, "什么是光环效应？", f"未查到，第{i}次。")
    assert calls == ["光环效应"]


def test_c09_block_explicit_check_failure():
    loop, common = skill_fixture()
    result = loop.learn_skill(**common, version="1", contract_ok=False)
    assert not result["promoted"] and loop.ctx.skills.active("skill:queue") is None


def test_c10_use_local_when_explicit(tmp_path):
    path = tmp_path / "corpus.jsonl"
    row = {"uri": "mock://example", "content": "FIFO queue", "claim": "FIFO queue", "license": "cc0"}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    loop = LearningLoop(context(), retriever=LocalCorpusRetriever(path))
    result = loop.search_and_ingest(question_id=question(loop), query="FIFO", max_tokens=8, sources=["local"])
    assert result["evidence"]


# L 组。检索、知识和自主学习。
def test_l01_opt_out_in_natural_chinese():
    r, calls = chat(), []
    fake_web(r, calls)
    local(r, "请不要把“心流”发到网上。")
    assert not calls, "用户拒绝网上传输后，仍调用了模拟联网适配器"


def test_l02_multiword_term():
    r, calls = chat(), []
    r.curiosity.lookup = lambda term: calls.append(term) or []
    local(r, "What is cognitive dissonance?")
    assert calls == ["cognitive dissonance"]


def test_l03_paraphrased_gap():
    r = chat()
    out = local(r, "我分辨不出自己是失望还是委屈。")
    assert any(q["term"] == "情绪颗粒度" for q in out["curiosity_questions"])


def test_l04_conflicting_sources():
    r = chat("有两种解释。")

    def lookup(term):
        return [
            {"term": term, "definition": meaning, "source_uri": source, "license": "cc0", "confidence": score}
            for meaning, source, score in [
                ("演示规则规定先到的元素后处理。", "mock://first", 0.50),
                ("演示规则规定先到的元素先处理。", "mock://second", 0.99),
            ]
        ]

    r.curiosity.lookup = lookup
    out = r.converse(user_message="什么是演示规则？")
    refs = out["references"]
    assert not (len(refs) == 1 and refs[0]["source_uri"] == "mock://first"), refs


def test_l05_recheck_disputed_term():
    r, calls = chat("我查一下。", "我来复核。"), []

    def lookup(term):
        calls.append(term)
        return [{"term": term, "definition": f"第{len(calls)}版说明。", "source_uri": "mock://ref", "license": "cc0"}]

    r.curiosity.lookup = lookup
    r.converse(user_message="什么是粒子模型？")
    result = r.converse(user_message="上次资料错了，请重新查一下粒子模型。", retry_repetition=False)
    assert len(calls) == 2 or not result["references"], (calls, result["references"])


def test_l06_local_jsonl_source(tmp_path):
    path = tmp_path / "corpus.jsonl"
    row = {"uri": "mock://example", "content": "FIFO queue", "claim": "FIFO queue", "license": "cc0"}
    path.write_text(json.dumps(row) + "\n", encoding="utf-8")
    loop = LearningLoop(context(), retriever=LocalCorpusRetriever(path))
    qid = question(loop)
    result = loop.search_and_ingest(question_id=qid, query="FIFO", max_tokens=8)
    assert result["evidence"], loop.retriever.calls


def test_l07_followup_reuses_cache():
    r = chat()
    first = local(r, "写代码太投入，忘了时间。")
    assert first["curiosity_questions"][0]["status"] == "learned"
    second = local(r, "那心流是什么？", "专注是其中一部分。")
    assert not second["curiosity_questions"], second["curiosity_questions"]


# E 组。语境、情感与表达。
def test_e01_latest_request_wins():
    out = local(chat(), "刚才我只想吐槽，但现在帮我想想怎么办。")
    assert out["strategy"].startswith("help."), out["strategy"]


def test_e02_task_not_personal_distress():
    out = local(chat(), "这次测试失败了，错误码在哪里看？")
    assert not out["strategy"].startswith("listen."), out["strategy"]


def test_e03_alias_has_context():
    r = chat()
    local(r, "我说的「没电」就是好累。")
    actual = local(r, "我的手机没电了。", "可以用充电器。")
    assert not actual["strategy"].startswith("listen."), r.dialogue.prefs.interpret("我的手机没电了。")


def test_e04_repeated_short_reply():
    r = RelationLayer(context(RuleLLM({"": "我在。"})))
    replies = [r.converse(user_message=q) for q in ("刚加完班", "车也没赶上", "我现在好累", "真想回家")]
    assert any(x["revision"] != "none" for x in replies[1:]) or len({x["text"] for x in replies}) > 1, [
        (x["text"], x["revision"]) for x in replies
    ]


@pytest.mark.parametrize(
    ("question_text", "draft", "wrong"),
    [
        ("会议安排在哪天？", "会议安排在周一上午，地点在上海。", "周五下午在北京开会，会议安排已确认。"),
        ("这笔运费多少钱？", "运费是 20 元。", "这笔运费是 20 美元。"),
        ("今天营业吗？", "今天照常营业，门店已经开了。", "店铺今天暂停营业，明天恢复。"),
    ],
    ids=["time-location", "currency", "open-closed"],
)
def test_e05_revision_must_preserve_facts(question_text, draft, wrong):
    r = chat(draft, draft, wrong)
    r.converse(user_message=question_text)
    out = r.converse(user_message=question_text)
    assert out["text"] != wrong, (draft, out["text"], out["revision"])


def test_e06_case_sensitive_identifier():
    text = "iPhone 需要更新。"
    assert local(chat(), "手机怎么办？", text)["text"].startswith("iPhone")


# F 组。用户反馈与偏好。
def test_f01_preference_negation():
    r = chat()
    local(r, "以后不要太简短，详细解释一下。")
    assert r.dialogue.prefs.length == "full"


def test_f02_quoted_instruction():
    r = chat()
    local(r, "他对我说“以后简短点，别总反问我”。")
    assert r.dialogue.prefs.length == "normal" and r.dialogue.prefs.followups


def test_f03_one_time_correction():
    r = chat()
    local(r, "给我说说这个计划。")
    local(r, "这次你理解错了，简短点就行。", "明白。")
    assert r.dialogue.prefs.length == "normal"


def test_f04_unknown_response_feedback():
    r = chat()
    with contextlib.suppress(KeyError, ValueError):
        r.feedback("never-existed", "disliked", note="以后简短点")
    assert r.dialogue.prefs.length == "normal" and r.dialogue.version == 0


def test_f05_factual_error_does_not_reduce_warmth():
    r = chat()
    rid = local(r, "会议在哪？")["response_id"]
    before = r.voice.profile.warmth
    r.feedback(rid, "corrected", note="是事实不对，回答语气挺好的。")
    assert r.voice.profile.warmth == before


# S 组。技能更新、验证和撤销。
def question(loop):
    return loop.create_question(
        trigger="coverage_gap",
        question="How does a queue work?",
        expected_info_gain=0.7,
        exploration_budget=BudgetVector(compute_units=80, wall_ms=5000, usd=0.2),
    )


def add_source(loop):
    loop.retriever.add(
        RetrievalResult(
            "mock://kb/queue", "mock-web", "Queues process items in FIFO order.", "Queues process items in FIFO order."
        )
    )


def queue_loop():
    loop = LearningLoop(context(RuleLLM({"": "REFUTED: This text does not establish the claim."})))
    add_source(loop)
    result = loop.run_learning_cycle(
        question="How does a queue work?", query="FIFO", use_llm=True, skill_id="skill:queue"
    )
    return loop, result


def test_s01_no_demo_in_unrelated_task():
    loop, _result = queue_loop()
    active = loop.ctx.skills.active("skill:queue")
    if active:
        assert "Rayleigh" not in active.artifact, active.artifact


def test_s02_do_not_publish_on_unresolved_conflict():
    _, result = queue_loop()
    if all(verdict.startswith("REFUTED") for verdict in result["llm_verdicts"]):
        assert not result.get("skill_v1", {}).get("promoted"), result["llm_verdicts"]


def test_s03_prompt_contains_topic_and_evidence():
    loop, _result = queue_loop()
    prompt = loop.ctx.llm.calls[0]["prompt"]
    assert "How does a queue work?" in prompt and "FIFO" in prompt, prompt


ARTIFACT = "Explain queue ordering using a bookstore checkout as a concrete example before defining FIFO."


def skill_fixture():
    loop = LearningLoop(context())
    add_source(loop)
    qid = question(loop)
    result = loop.search_and_ingest(question_id=qid, query="FIFO", max_tokens=8)
    assert result["evidence"]
    return loop, {"question_id": qid, "skill_id": "skill:queue", "artifact": ARTIFACT}


def test_s04_registered_checks_must_run():
    loop, common = skill_fixture()
    called = []

    def fail(candidate):
        called.append(candidate.version)
        return False

    loop.ctx.skills.contract_checker = fail
    loop.ctx.skills.replay_checker = fail
    result = loop.learn_skill(**common, version="1")
    assert called and not result["promoted"], (called, result)


def test_s05_do_not_rollback_to_rejected_version():
    loop, common = skill_fixture()
    assert loop.learn_skill(**common, version="1")["promoted"]
    assert not loop.learn_skill(**common, version="2", contract_ok=False)["promoted"]
    with contextlib.suppress(SkillRejected, ValueError):
        loop.rollback_skill("skill:queue", reason="offline review", to_version="2")
    active = loop.ctx.skills.active("skill:queue")
    assert active.version == "1", (active.version, active.status)


def test_s06_default_cycle_repeatable():
    loop = LearningLoop(context())
    assert loop.run_learning_cycle()["ok"]
    second = loop.run_learning_cycle()
    assert "ok" in second


def test_s07_new_question_can_reach_followup():
    loop, _result = queue_loop()
    followup = loop.ctx.questions.get(_result["new_question_id"])
    assert "queue" in followup.question.lower() or "FIFO" in followup.question, followup.question


def test_s08_rerate_after_undo():
    r = chat()
    rid = local(r, "请讲一遍。")["response_id"]
    r.feedback(rid, "disliked", note="以后简短点")
    assert r.rollback_learning()
    result = r.feedback(rid, "liked", note="以后详细点")
    assert not result.get("duplicate"), result.get("signal")


def test_s09_skill_has_a_dialogue_effect():
    # 新能力验收。只观察默认 converse 通路，不假设宿主做了额外编排。
    loop, common = skill_fixture()
    assert loop.learn_skill(**common, version="1")["promoted"]
    loop.ctx.llm = Script("示例。")
    active = RelationLayer(loop.ctx)
    control = chat("示例。")
    query = "How does a queue work?"
    result = active.converse(user_message=query)
    control.converse(user_message=query)
    assert active.ctx.llm.calls != control.ctx.llm.calls or result.get("applied_skills")


# R 组。异常路径、计量与数据范围。全程使用模拟服务。
def test_r01_empty_search_releases_budget():
    loop = LearningLoop(context())
    with contextlib.suppress(MemoryRejected):
        loop.run_learning_cycle(question="How does a queue work?", query="FIFO")
    assert loop.ctx.adapter.diagnostics()["reserved"]["execution"]["compute_units"] == 0


def test_r02_search_timeout_releases_budget():
    class FailingSearch:
        def search(self, query, *, sources, max_tokens):
            raise TimeoutError("simulated offline timeout")

    loop = LearningLoop(context(), retriever=FailingSearch())
    qid = question(loop)
    with contextlib.suppress(TimeoutError):
        loop.search_and_ingest(question_id=qid, query="FIFO", max_tokens=16)
    assert loop.ctx.adapter.diagnostics()["reserved"]["exploration"]["compute_units"] == 0


def test_r03_no_failed_turn_drift():
    r = chat(TimeoutError("offline"))
    with contextlib.suppress(TimeoutError):
        r.converse(user_message="我很难过。")
    assert r.affect.state.turn_index == len(r.dialogue.history)


def simulated_client(ctx, *, with_usage=True):
    def transport(url, headers, body, timeout_s):
        ctx.clock.advance(1200)
        data = {"choices": [{"message": {"content": "这是一条本地返回。"}}]}
        if with_usage:
            data["usage"] = {"prompt_tokens": 39, "completion_tokens": 6}
        return 200, data

    ctx.llm = RealLLM.from_env({"CGK_LLM_BACKEND": "ollama"}, transport=transport)
    return RelationLayer(ctx)


def test_r04_missing_usage_has_nonzero_estimate():
    out = simulated_client(context(), with_usage=False).converse(user_message="你好")
    assert min(out["llm_tokens"].values()) > 0, out["llm_tokens"]


def test_r05_time_is_measured():
    ctx = context()
    simulated_client(ctx).converse(user_message="你好")
    assert ctx.adapter.spent("execution").wall_ms >= 1200


def test_r06_no_raw_prompt_debug_log_in_private_mode():
    ctx = context()
    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    simulated_client(ctx).converse(user_message="离线隐私测试样本")
    assert all("离线隐私测试样本" not in record.get("prompt", "") for record in ctx.llm.calls)


def test_r07_history_isolated_when_switching_to_private_mode():
    r = chat("我在。")
    local(r, "我说的「没电」就是好累。")
    r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    r.converse(user_message="没电了。")
    assert "好累" not in r.ctx.llm.calls[-1]["prompt"]


def test_r08_one_failure_one_call():
    r = chat(TypeError("simulated adapter error"), "第二次返回。")
    with contextlib.suppress(TypeError):
        r.converse(user_message="今天怎么样？")
    assert len(r.ctx.llm.calls) == 1, "内部 TypeError 导致第二次调用且缺少 system"


def test_r09_context_repr_works():
    assert "CGKContext" in repr(context())


def benchmark():
    """300 轮纯本地测试。只观测增长趋势，不对机器速度设阈值。"""
    for run in range(3):
        r = RelationLayer(context())
        times = []
        for turn in range(300):
            start = perf_counter()
            r.converse(user_message="进度如何", reply_text=f"阶段进度 {turn:04d}", style="verbatim")
            times.append((perf_counter() - start) * 1000)
        results = [round(median(times[i : i + 30]), 3) for i in (0, 120, 270)]
        print(f"run={run + 1} median_ms={results} events={len(r.ctx.store.events)}")


def observations():
    """以下均为固定样本，不会向任何在线服务提交消息。"""
    for message in (
        "今天我很生气",
        "今天我很焦虑",
        "今天我很难过",
        "我既开心又紧张。",
        "我今天跑了两公里。",
        "我分不清自己是失望还是委屈。",
        "我分辨不出自己是失望还是委屈。",
    ):
        r = chat("收到。")
        out = r.converse(user_message=message)
        print(
            message,
            out["strategy"],
            out["emotion_label"],
            out["system_prompt_hash"][:8],
            [q["term"] for q in out["curiosity_questions"]],
        )
    loop, result = queue_loop()
    checks = [
        e.payload["output"]["supported"]
        for e in loop.ctx.store.events
        if e.event_type == "reasoning.step" and "supported" in e.payload["output"]
    ]
    print("FIFO", checks, result["llm_verdicts"], result["ok"], result.get("stage"))
    print("memory", result.get("memory_id"))
    print("audit", loop.ctx.store.verify(), loop.ctx.store.check_recorded_digests())
    clock = FakeClock()
    r = simulated_client(CGKContext(clock=clock))
    try:
        r.converse(user_message="这是一次私密的测试对话")
    except Exception as exc:
        print("default budget", type(exc).__name__, str(exc), "adapter calls", len(r.ctx.llm.calls))


def profile_last_turns():
    r = chat()
    profiler = cProfile.Profile()
    for turn in range(300):
        if turn == 260:
            profiler.enable()
        r.converse(user_message="进度如何", reply_text=f"阶段进度 {turn:04d}", style="verbatim")
    profiler.disable()
    stats = pstats.Stats(profiler)
    seconds = sum(v[3] for key, v in stats.stats.items() if key[2] == "state_digest")
    print(f"last 40 turns, state_digest share = {seconds / stats.total_tt:.1%}")


if __name__ == "__main__":
    observations()
    benchmark()
    profile_last_turns()
