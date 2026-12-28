"""Isolated outreach, recall, research and longitudinal preference checks."""

import json
from dataclasses import replace
from pathlib import Path

import pytest
from test_cognitive_kernel import context, make, sources
from test_contextual_initiative import policy
from test_long_term_continuity import chat

from agh_cgk.adapters.llm_real.client import LLMError
from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, HOUR, AutonomyPolicy, conversational_invitation, research_quality
from agh_cgk.user_relation.continuity import OutcomeWindow, topic_reference


@pytest.mark.parametrize(
    "body",
    [
        "听说会议结束多久了？",
        "面试通过了，恭喜你！",
        "会议怎么样了？",
        "面试顺利吗？有结果吗？",
        "面试想聊吗？记得回复我",
        "会议" + "好" * 66,
    ],
)
def test_pressure_or_assumptions_rejected(body):
    assert not conversational_invitation(body)


def test_one_invitation_per_event_and_rotation(tmp_path):
    sent = []
    cfg = policy(conversational_outreach=True, affect_outreach=False)
    ctx = context("面试那件事，还想聊聊吗？", "会议那件事，想说的话我听着。", "项目怎么样了？")
    prompts = []
    for category in ("interview", "meeting", "project"):
        k = make(tmp_path, policy=cfg, send=lambda key, body: sent.append(body) or True)
        k.note_user_activity(ctx)
        assert k.note_recent_event(ctx, category=category, phase="recent")
        ctx.clock.advance(3 * HOUR)
        out = k.tick(ctx)
        assert out["status"] == ("draft_rejected" if category == "project" else "sent")
        prompts.append(ctx.llm.calls[-1]["prompt"])
        ctx.clock.advance(DAY - 3 * HOUR)
    assert len(set(prompts)) == 3 and len(ctx.llm.calls) == 3 and len(sent) == 2
    assert "重点是意愿" in prompts[0] and "陈述句" in prompts[1] and "此刻" in prompts[2]
    assert all(text not in json.dumps(k.store.snapshot(), ensure_ascii=False) for text in sent)


@pytest.mark.parametrize("name", ["conversational_outreach", "require_source_diversity"])
def test_policy_defaults(name):
    assert getattr(AutonomyPolicy(), name) is (name == "require_source_diversity")
    with pytest.raises(ValueError):
        AutonomyPolicy(**{name: "yes"})


def test_only_admitted_independent_origins_count(tmp_path):
    a, b = sources("queue")
    same = replace(b, source_uri="local://first/other")
    bad = replace(b, content="queue copied", polluted=True)
    provider = MockRetriever([a, same, bad])
    k = make(tmp_path, provider=provider, policy=AutonomyPolicy(enabled=True, require_source_diversity=True))
    out = k.tick(context())
    assert out["status"] == "unresolved evidence"
    assert out["research_quality"] == {
        "rows": 2,
        "origins": 1,
        "distinct_texts": 2,
        "claims": 1,
        "verdict": "single_origin",
        "rejected": 1,
    }
    assert not k.skill_store.active_keys()
    state = k.store.snapshot()["topics"]["queue"]
    assert state["last_quality"] == out["research_quality"] and state["failures"] == 1
    assert len(provider.calls) == 1
    assert a.content not in json.dumps(state)


def test_diverse_still_requires_review(tmp_path):
    cfg = AutonomyPolicy(enabled=True, require_source_diversity=True)
    for name, accepted in (("allow", True), ("deny", False)):
        folder = tmp_path / name
        folder.mkdir()
        k = make(folder, policy=cfg, contract=lambda c, ok=accepted: ok)
        out = k.tick(context())
        assert out["research_quality"]["verdict"] == "diverse"
        assert (out["status"] == "promoted") == accepted


def test_quality_does_not_count_mirrors_as_confirmations():
    a, b = sources("queue")
    assert research_quality([])["verdict"] == "empty"
    assert research_quality([a, replace(b, content="  " + a.content.upper())])["verdict"] == "duplicate_text"
    assert research_quality([a, replace(b, claim="other")])["verdict"] == "conflicting"
    assert research_quality([a, replace(b, source_uri="https://[")])["verdict"] == "incomplete"
    assert (
        research_quality(
            [
                replace(a, source_uri="https://www.example.org/page"),
                replace(b, source_uri="http://example.org:80/mirror"),
            ]
        )["verdict"]
        == "single_origin"
    )


def test_recall_change_across_restart_and_expiry(tmp_path):
    rel = chat()
    rel.converse(user_message="我准备面试很紧张。", reply_text="好。")
    rel.ctx.clock.advance(3 * DAY)
    rel.converse(user_message="我面试结束了，终于松了口气。", reply_text="好。")
    path = str(tmp_path / "profile.json")
    rel.persist_state(path)
    restored = chat(clock=rel.ctx.clock)
    restored.load_state(path)
    query = "还记得我之前面试时的心情吗？"
    for days, term in ((0, "后来"), (31, "更早那次")):
        restored.ctx.clock.advance(days * DAY)
        answer = restored.converse(user_message=query)["text"]
        assert answer.index("紧张") < answer.index("释然") and term in answer
    restored.ctx.clock.advance(151 * DAY)
    assert "没有" in restored.converse(user_message=query)["text"]
    assert not restored.ctx.llm.calls


@pytest.mark.parametrize("age,expected", [(0, "过去一天内"), (DAY, "过去一周内"), (7 * DAY, "一周或更早")])
def test_reference_coarse_age_only(age, expected):
    data = {"interview": {"previous": None, "scene": "joy", "count": 1, "last_ms": 15}}
    ref = topic_reference(data, "面试", 15 + age)
    assert ref["recency"] == expected and "last_ms" not in ref
    assert topic_reference(data, "面试", 14) is None


def test_rolling_scores_are_reversible_with_delayed_votes():
    ledger = OutcomeWindow()
    key = "anxiety.space"
    base = {key: 4}
    for i in range(9):
        ledger.record(
            str(i), "anxiety", {"fallback"} if i == 8 else set(), repaired=False, strategy=key, model_calls=int(i != 7)
        )
    ratings = {str(i): "liked" for i in range(4)}
    ratings.update({"4": "ignored", "5": "disliked", "6": "corrected", "7": "liked", "8": "liked"})
    assert ledger.rolling_scores(dict(reversed(list(ratings.items()))), base)[key] < 0
    assert base[key] == 4
    del ratings["6"]
    assert ledger.rolling_scores(ratings, base)[key] > 0
    assert ledger.rolling_scores({"0": "disliked", "1": "disliked"}, base) == base


def test_short_opener_request_keeps_user_context_only():
    rel = chat("你好，很高兴认识你。", focused_context=True)
    rel.converse(user_message="我准备面试的时候又很紧张。", reply_text="这条不应传递。")
    rel.converse(user_message="我想要一句能自然开场的话。", learn_unknown=False)
    prompt = rel.ctx.llm.calls[-1]["prompt"]
    assert "面试" in prompt and "这条不应传递" not in prompt


def test_flash_protocol_is_pinned_and_counts_only_final_text(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from longitudinal_outreach import FlashProbe

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    with pytest.raises(LLMError):
        FlashProbe()
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only")
    monkeypatch.setenv("CGK_LLM_BASE_URL", "https://example.invalid")
    model = FlashProbe()

    def transport(url, headers, body, timeout):
        assert url.startswith("https://api.deepseek.com/")
        assert body["model"] == "deepseek-flash" and body["thinking"] == {"type": "disabled"}
        return 200, {
            "choices": [{"message": {"content": "好的", "reasoning_content": "private"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 2},
        }

    model.client.transport = transport
    assert model.complete("test") == "好的"
    assert (model.calls, model.total_in, model.total_out) == (1, 12, 2)


def test_rejected_unverified_time_does_not_get_second_attempt(tmp_path):
    k = make(tmp_path, policy=policy(conversational_outreach=True), send=lambda *_: pytest.fail("unexpected send"))
    ctx = context("我们可以聊聊会议的事情，你对下周的会议有什么想法吗？")
    k.note_user_activity(ctx)
    assert k.note_recent_event(ctx, category="meeting", phase="recent")
    ctx.clock.advance(3 * HOUR)
    assert k.tick(ctx)["status"] == "draft_rejected"
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["status"] == "idle_or_cap"
    assert len(ctx.llm.calls) == 1
    assert not conversational_invitation("你刚才提到的那件事聊完了想不想换话题聊聊面试啊？")


def test_rolling_preference_reopens_and_rollback_removes_last_vote(tmp_path):
    rel = chat(longitudinal_feedback=True)
    strategy = "anxiety.space"
    for i, signal in enumerate(("liked", "liked", "disliked", "disliked")):
        rid = f"trial-{i}"
        rel.dialogue.moves[rid] = "listen.space"
        rel.dialogue.expression_moves[rid] = strategy
        rel.dialogue.outcomes.record(rid, "anxiety", set(), repaired=False, strategy=strategy, model_calls=1)
        rel.feedback(rid, signal)
        assert rel.feedback(rid, signal)["duplicate"]
    path = str(tmp_path / "profile.json")
    rel.persist_state(path)
    restored = chat(longitudinal_feedback=True)
    restored.load_state(path)
    assert restored.expression_evaluation()["rolling_expression_scores"][strategy] < 0
    assert restored.rollback_learning()
    assert restored.expression_evaluation()["rolling_expression_scores"][strategy] > 0
    restored.longitudinal_feedback = False
    assert "rolling_expression_scores" not in restored.expression_evaluation()


def test_flash_aborts_after_missing_output(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from longitudinal_outreach import FlashProbe

    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-only")
    model = FlashProbe()
    model.client.transport = lambda *_: (200, {"choices": [{"message": {"reasoning_content": "not a reply"}}]})
    with pytest.raises((ValueError, LLMError)):
        model.complete("test")
    with pytest.raises(RuntimeError):
        model.complete("blocked")
    assert len(model.client.usage) == 1


def test_bundled_corpus_compares_strict_and_observation_only(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from autonomous_agent import CATALOG, make_kernel

    for strict in (False, True):
        k = make_kernel(
            tmp_path / str(strict),
            policy=AutonomyPolicy(enabled=True, research_daily=12, require_source_diversity=strict),
        )
        ctx = context()
        reports = [k.tick(ctx) for _ in CATALOG]
        assert {r["topic"] for r in reports} == {topic.key for topic in CATALOG}
        for report in reports:
            if report["topic"] == "initiative":
                assert report["research_quality"]["verdict"] == "single_origin"
                assert report["status"] == ("unresolved evidence" if strict else "promoted")
            else:
                assert report["research_quality"]["verdict"] == "diverse"
                assert report["status"] == "promoted"


@pytest.mark.parametrize("erase", ["forget", "revoke", "message"])
def test_shape_suppression_is_bounded_and_erasable(tmp_path, erase):
    cfg = policy(conversational_outreach=True, affect_outreach=False)
    ctx = context("想不想聊聊面试？", "要不要聊聊会议？", "项目你想聊哪部分？", "说起考试，如果你想聊我愿意听。")

    def reopen():
        return make(tmp_path, policy=cfg, send=lambda *_: True)

    for category in ("interview", "meeting", "project", "exam"):
        kernel = reopen()
        kernel.note_user_activity(ctx)
        assert kernel.note_recent_event(ctx, category=category, phase="recent")
        ctx.clock.advance(3 * HOUR)
        assert kernel.tick(ctx)["status"] == ("draft_rejected" if category == "meeting" else "sent")
        ctx.clock.advance(DAY - 3 * HOUR)
    log = kernel.store.snapshot()["log"]
    assert [r["invitation_shape"] for r in log if "invitation_shape" in r] == ["angle", "conditional"]
    assert [r["invitation"] for r in log if "invitation" in r] == [3]
    if erase == "forget":
        kernel.forget_recent_events()
    elif erase == "revoke":
        kernel.set_outreach_consent(False)
    else:
        kernel.note_user_activity(ctx, "以后别再主动联系我")
    assert not any("invitation_shape" in r or "invitation" in r for r in reopen().store.snapshot()["log"])


def test_longitudinal_evidence_replay_enforces_same_timeline(monkeypatch):
    root = Path(__file__).resolve().parents[2]
    monkeypatch.syspath_prepend(str(root / "examples"))
    from check_longitudinal import summarize

    for name in ("base", "rejected", "rotation", "overfiltered", "final"):
        path = root / "docs" / "evaluation" / f"longitudinal-7b-{name}.jsonl"
        rows = list(map(json.loads, path.read_text(encoding="utf-8").splitlines()))
        summary = summarize(rows)
        assert summary["drafts"] == 8 and summary["captured"] + summary["rejected"] == 8
        if name == "base":
            assert summary["status_questions"] == 7
        if name == "final":
            assert rows[-2]["reply"].index("释然") < rows[-2]["reply"].index("紧张")
            assert rows[24]["rolling_scores"]["anxiety.uncertainty"] < rows[24]["base_scores"]["anxiety.uncertainty"]
        with pytest.raises(ValueError):
            summarize(rows[:-1])
        with pytest.raises(ValueError):
            summarize([dict(rows[0], day=45), *rows[1:]])
        with pytest.raises(ValueError):
            summarize([dict(rows[0], synthetic_feedback="ignored"), *rows[1:]])


def test_shape_suppression_expires_even_without_intervening_sends(tmp_path):
    cfg = policy(conversational_outreach=True, affect_outreach=False)
    ctx = context("想不想聊聊面试？", "要不要聊聊会议？")
    for category in ("interview", "meeting"):
        k = make(tmp_path, policy=cfg, send=lambda *_: True)
        k.note_user_activity(ctx)
        assert k.note_recent_event(ctx, category=category, phase="recent")
        ctx.clock.advance(3 * HOUR)
        assert k.tick(ctx)["status"] == "sent"
        ctx.clock.advance(7 * DAY - 3 * HOUR)
    log = k.store.snapshot()["log"]
    assert [r["invitation_shape"] for r in log if "invitation_shape" in r] == ["choice"]
    assert not conversational_invitation("会议期间有啥新鲜事，愿意听你的。")


@pytest.mark.parametrize(
    "body",
    [
        "面试怎么样了？",
        "我们聊聊会议结果，你觉得怎么样？",
        "聊聊面试怎么样，你觉得怎么样？",
        "我们可以聊聊昨天的会议，你觉得怎么样？",
        "会议的情况怎么样？",
        "面试怎么样？我们聊聊，你觉得怎么样？",
    ],
)
def test_proposal_tag_does_not_excuse_status_or_assumptions(body):
    assert not conversational_invitation(body)


def test_replay_original_drafts_through_live_gate(tmp_path):
    path = Path(__file__).resolve().parents[2] / "docs/evaluation/longitudinal-7b-final.jsonl"
    rows = [row for row in map(json.loads, path.read_text(encoding="utf-8").splitlines()) if row["turn"] == 4]
    cfg = policy(conversational_outreach=True, affect_outreach=False)
    sent = []
    ctx = context(*(row["draft"] for row in rows))
    last = 0
    accepted = []
    for row in rows:
        ctx.clock.advance((row["day"] - last) * DAY)
        last = row["day"]
        kernel = make(tmp_path, policy=cfg, send=lambda _, body: sent.append(body) or True)
        kernel.note_user_activity(ctx)
        assert kernel.note_recent_event(ctx, category=row["event"], phase="recent")
        ctx.clock.advance(4 * HOUR)
        status = kernel.tick(ctx)["status"]
        assert status in ("sent", "draft_rejected")
        if status == "sent":
            accepted.append(row["session"])
        ctx.clock.advance(DAY - 4 * HOUR)
        last += 1
    assert accepted == [1, 2, 3, 4, 6, 7]
    assert len(sent) == len(set(sent)) == 6 and len(ctx.llm.calls) == 8


@pytest.mark.parametrize("calls,flags", [(0, []), (1, ["fallback"])])
def test_uncertain_attribution_cannot_train_sparse_base(calls, flags):
    rel = chat(longitudinal_feedback=True)
    rid = "example"
    rel.dialogue.moves[rid] = "listen.space"
    rel.dialogue.expression_moves[rid] = "anxiety.space"
    rel.dialogue.outcomes.record(
        rid, "anxiety", set(flags), repaired=False, strategy="anxiety.space", model_calls=calls
    )
    rel.feedback(rid, "liked")
    assert not rel.dialogue.prefs.expression_scores
    assert not rel.expression_evaluation()["rolling_expression_scores"]


def test_reformatted_copy_is_not_independent_text():
    a, b = sources("queue")
    copy = "“" + a.content.replace("q", "ｑ").replace(" ", "\u200b") + "。”"
    assert research_quality([a, replace(b, content=copy)])["verdict"] == "duplicate_text"
