"""Planning alternatives, explicit predictions and feedback from independent evidence."""

from pathlib import Path

import pytest
from test_cognitive_kernel import context, make, sources
from test_long_term_continuity import chat

from agh_cgk.adapters.llm_real.client import LLMError, RealLLM
from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, AutonomyPolicy, ResearchTopic
from agh_cgk.research_progress import evidence_patterns


def test_hypothesis_and_verified_recovery(tmp_path):
    ctx = context()

    def trial(rows):
        k = make(
            tmp_path, provider=MockRetriever(rows), policy=AutonomyPolicy(enabled=True, require_source_diversity=True)
        )
        plan = k.research_plan(ctx)["choices"][0]
        result = k.tick(ctx)
        assert result["hypothesis"] == plan["hypothesis"]
        ctx.clock.advance(3 * DAY)
        return result, k.research_plan(ctx)["gaps"]["queue"]

    first, gap = trial(sources("queue")[:1])
    assert first["hypothesis_result"] == "insufficient"
    assert gap["open_issue"] == "single_origin" and not gap["verified_recoveries"]
    second, gap = trial(sources("queue"))
    assert second["reflection"] == "verified_recovery" and gap["verified_recoveries"] == 1
    assert not gap["open_issue"]
    stable, _ = trial(sources("queue"))
    assert stable["hypothesis"] == "prior_claim_stable" and stable["hypothesis_result"] == "supported"
    changed, _ = trial(sources("queue", "queue verification updated"))
    assert changed["hypothesis_result"] == "changed_claim"
    conflict, gap = trial(sources("queue") + sources("queue", "queue verification changed"))
    assert conflict["hypothesis_result"] == "conflicting" and gap["open_issue"] == "conflicting"
    again, gap = trial(sources("queue", "queue verification updated"))
    assert again["status"] == "unchanged" and again["reflection"] == "unresolved"
    assert gap["verified_recoveries"] == 1


def test_evidence_does_not_override_host_rejection(tmp_path):
    k = make(tmp_path, replay=lambda _: False)
    out = k.tick(context())
    assert out["hypothesis_result"] == "supported"
    assert out["status"] == "rejected" and out["reflection"] == "needs_review"
    assert not k.skill_store.active_keys()
    later = context()
    later.clock.advance(3 * DAY)
    assert "counterexamples" in k.research_plan(later)["choices"][0]["question"]


def test_abstraction_keeps_counterexamples():
    rows = [
        {"phase": "acquisition", "topic": key, "verdict": "diverse", "status": s}
        for key, s in (("one", "promoted"), ("one", "promoted"), ("two", "rejected"))
    ]
    assert not evidence_patterns(rows[:2])
    assert evidence_patterns(rows) == [
        {
            "phase": "acquisition",
            "topics": 2,
            "evidence": "diverse",
            "attempts": 3,
            "promoted": 2,
            "unsuccessful": 1,
            "unchanged": 0,
        }
    ]


@pytest.mark.parametrize(("strategy", "first"), [("balanced", "urgent"), ("unlock", "base")])
def test_strategy_preview_matches_tick(tmp_path, strategy, first):
    topics = (
        ResearchTopic("base", "base", priority=0),
        ResearchTopic("child", "child", priority=0.1, requires=("base",)),
        ResearchTopic("urgent", "urgent", priority=1),
    )
    k = make(
        tmp_path,
        topics=topics,
        provider=MockRetriever(sources("base") + sources("urgent")),
        policy=AutonomyPolicy(enabled=True, research_daily=1, research_strategy=strategy),
    )
    ctx = context()
    plan = k.research_plan(ctx)
    assert plan["strategies"]["balanced"]["topic"] == "urgent"
    assert plan["strategies"]["unlock"]["minimum_attempts"] == 2
    assert not plan["strategies"]["unlock"]["fits_daily_quota"]
    assert plan["choices"][0]["topic"] == first
    assert not k.retriever.calls
    result = k.tick(ctx)
    assert result["topic"] == first and result["strategy"] == strategy
    assert k.tick(ctx)["status"] == "idle_or_cap"


def test_protect_reviews_exposed_prerequisite_before_new_topic(tmp_path):
    topics = (
        ResearchTopic("base", "base"),
        ResearchTopic("child", "child", requires=("base",)),
        ResearchTopic("zzz", "zzz"),
    )
    policy = AutonomyPolicy(enabled=True, research_daily=2, research_strategy="protect")
    k = make(tmp_path, topics=topics, provider=MockRetriever(sources("base") + sources("child")), policy=policy)
    ctx = context()
    assert k.tick(ctx)["topic"] == "base"
    assert k.tick(ctx)["topic"] == "child"
    ctx.clock.advance(DAY)
    plan = k.research_plan(ctx)
    assert plan["strategies"]["protect"]["exposed_dependents"] == 1
    assert plan["strategies"]["balanced"]["topic"] == "zzz"
    assert k.tick(ctx)["topic"] == "base"
    with pytest.raises(ValueError):
        AutonomyPolicy(research_strategy="invalid")


@pytest.mark.parametrize(
    ("days", "text", "used"),
    [
        (8, "我的面试结束了，终于松了口气。", True),
        (31, "我的面试结束了，终于松了口气。", False),
        (8, "我的考试结束了，终于松了口气。", False),
        (8, "我的另一次面试让我松了口气。", False),
    ],
)
def test_emotional_transition_after_restart(tmp_path, days, text, used):
    rel = chat()
    rel.converse(user_message="我面试很紧张。", reply_text="好的。")
    path = str(tmp_path / "profile.json")
    rel.persist_state(path)
    restored = chat("终于能歇一会儿了。")
    restored.load_state(path)
    restored.ctx.clock.advance(days * DAY)
    restored.converse(user_message=text, learn_unknown=False)
    assert ("不推断结果或认定是同一件事" in restored.ctx.llm.calls[-1]["system"]) == used


def test_openai_request_and_usage():
    def transport(url, headers, body, timeout):
        assert url == "https://api.openai.com/v1/chat/completions"
        assert headers["Authorization"] == "Bearer fake"
        assert body["model"] == "gpt-4.1-mini" and body["max_completion_tokens"] == 64
        assert not body["store"] and "max_tokens" not in body and "thinking" not in body
        assert body["messages"][0]["role"] == "system"
        return 200, {"choices": [{"message": {"content": "OK"}}], "usage": {"prompt_tokens": 8, "completion_tokens": 1}}

    env = {"CGK_LLM_BACKEND": "openai", "OPENAI_API_KEY": "fake"}
    llm = RealLLM.from_env(env, transport=transport)
    assert llm.complete("hi", system="brief") == "OK"
    assert llm.total_tokens()["in"] == 8 and llm.total_tokens()["out"] == 1
    with pytest.raises(ValueError):
        RealLLM.from_env({**env, "CGK_LLM_BASE_URL": "https://example.org"})
    with pytest.raises(LLMError):
        RealLLM.from_env({"CGK_LLM_BACKEND": "openai"})


def test_fixed_gpt_session_replay(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from appraisal_timeline import DraftReplay, run

    model = DraftReplay()
    rows = run(model, tmp_path, False)
    assert len(rows) == 10 and all(r["observed"] == r["expected"] and r["reply"] for r in rows)
    with pytest.raises(RuntimeError):
        model.complete("No second draft")


@pytest.mark.parametrize(("code", "calls"), [("insufficient_quota", 1), ("rate_limit_exceeded", 3)])
def test_openai_429_retry_and_redaction(monkeypatch, code, calls):
    import io
    import json
    import urllib.error
    import urllib.request

    attempts = []

    def reject(request, timeout):
        attempts.append(request)
        body = json.dumps({"error": {"code": code, "message": "private"}}).encode()
        raise urllib.error.HTTPError(request.full_url, 429, "private", {}, io.BytesIO(body))

    monkeypatch.setattr(urllib.request, "urlopen", reject)
    client = RealLLM.from_env({"CGK_LLM_BACKEND": "openai", "OPENAI_API_KEY": "fake", "CGK_LLM_RETRY_SLEEP": "0"})
    with pytest.raises(LLMError) as caught:
        client.complete("hello")
    assert caught.value.status == 429
    assert len(attempts) == calls
    assert "private" not in client.usage[-1].error
    assert ("insufficient_quota" in str(caught.value)) == (calls == 1)


def test_local_timeline_model_selection(monkeypatch, tmp_path):
    import io
    import json
    import urllib.request

    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from appraisal_timeline import local_probe, run

    def serve(request, timeout):
        if isinstance(request, str):
            assert request == "http://127.0.0.1:8000/v1/models"
            return io.BytesIO(b'{"data":[{"id":"deepseek-v4.1-flash"}]}')
        assert request.full_url == "http://127.0.0.1:8000/v1/chat/completions"
        assert request.get_header("Authorization") == "Bearer ollama"
        assert json.loads(request.data)["model"] == "deepseek-v4.1-flash"
        response = io.BytesIO(b'{"choices":[{"message":{"content":"OK"}}],"usage":{"prompt_tokens":5}}')
        response.status = 200
        return response

    monkeypatch.setenv("OLLAMA_API_KEY", "private")
    monkeypatch.setattr(urllib.request, "urlopen", serve)
    with pytest.raises(ValueError, match="does not list"):
        local_probe("other", 8000)
    model = local_probe("deepseek-v4.1-flash", 8000)
    assert len(run(model, tmp_path, False)) == 10
    assert model.total_tokens()["in"] >= 50
