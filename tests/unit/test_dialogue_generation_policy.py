"""Task-scoped sampling, optional-revision accounting and provider compatibility."""

import math

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.adapters.llm_real.client import RealLLM
from agh_cgk.adapters.llm_real.config import ProviderConfig, provider_from_env
from agh_cgk.adapters.sampling import validate_temperature
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.continuity import OutcomeWindow
from agh_cgk.user_relation.generation import DialogueGenerationPolicy, compact_fixed_guidance
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


def context(model):
    return CGKContext(llm=model, budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10))


class SamplingMock(MockLLM):
    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, max_tokens=64, system=None, temperature=None):
        super().complete(prompt, max_tokens=max_tokens, system=system)
        self.calls[-1]["temperature"] = temperature
        return next(self.answers, "我听着。")


def make(*answers, **kwargs):
    return RelationLayer(context(SamplingMock(*answers)), generation_policy=DialogueGenerationPolicy(), **kwargs)


@pytest.mark.parametrize("value", [True, False, -0.01, 1.01, math.nan, math.inf, "0.5", []])
def test_temperature_rejects_nonportable_values(value):
    with pytest.raises(ValueError):
        validate_temperature(value)


def test_policy_sampling_selection_and_protected_intents():
    p = DialogueGenerationPolicy()
    assert (
        p.decide("我有点委屈", move="listen.detail", scene="hurt", style="natural", emotional=True).reason == "gentle"
    )
    assert (
        p.decide("真开心！", move="good_news.progress", scene="joy", style="playful", emotional=True).temperature
        == 0.65
    )
    assert (
        p.decide("我很开心", move="good_news.progress", scene="joy", style="natural", emotional=True).temperature
        == 0.55
    )
    assert p.decide("谢谢", move="talk.answer", scene="neutral", style="natural", emotional=False).temperature is None
    for query in ("我的代码出错了", "我想死", "账户密码是什么", "9点开会", "我想问问用药"):
        assert p.decide(query, move="listen.detail", scene="hurt", style="gentle", emotional=True).reason == "guarded"
    assert (
        p.decide("我很紧张，请给我方法", move="help.next", scene="anxiety", style="natural", emotional=True).temperature
        == 0.1
    )
    assert (
        p.decide(
            "我有点慌", move="listen.detail", scene="anxiety", style="gentle", emotional=True, revision=True
        ).temperature
        == 0.2
    )
    assert (
        p.decide(
            "我有点慌",
            move="listen.detail",
            scene="anxiety",
            style="gentle",
            emotional=True,
            revision=True,
            critical=True,
        ).temperature
        == 0.1
    )


@pytest.mark.parametrize(
    "kwargs",
    [
        {"guarded_temperature": 0.4},
        {"gentle_temperature": 0.6},
        {"revision_temperature": 0.6},
        {"optional_window": 0},
        {"max_optional_revisions": 17},
        {"max_optional_share": -0.1},
        {"sampling_enabled": "true"},
        {"expressive_temperature": None},
    ],
)
def test_invalid_policy_arguments(kwargs):
    with pytest.raises(ValueError):
        DialogueGenerationPolicy(**kwargs)


def test_adapter_legacy_signature_skips_temperature_and_calls_once():
    ctx = context(MockLLM({"hi": "hello"}))
    result = ctx.call_llm("hi", idempotency_key="a", temperature=0.5)
    assert result["text"] == "hello"
    assert result["temperature_requested"] == 0.5 and result["temperature_forwarded"] is None
    assert len(ctx.llm.calls) == 1


def test_adapter_explicit_keyword_forwarded_and_false_capability_respected():
    ctx = context(SamplingMock("one", "two"))
    out = ctx.call_llm("hi", idempotency_key="a", temperature=0.55)
    assert out["temperature_forwarded"] == 0.55
    assert ctx.llm.calls[-1]["temperature"] == 0.55
    ctx.llm.temperature_supported = False
    out = ctx.call_llm("hi", idempotency_key="b", temperature=0.65)
    assert out["temperature_forwarded"] is None
    assert ctx.llm.calls[-1]["temperature"] is None
    assert len(ctx.llm.calls) == 2


def test_kwargs_only_adapter_requires_explicit_capability():
    class Adapter(MockLLM):
        def complete(self, prompt, *, max_tokens=64, **kwargs):
            self.calls.append(kwargs)
            return "OK"

    ctx = context(Adapter())
    assert ctx.call_llm("hi", idempotency_key="a", temperature=0.5)["temperature_forwarded"] is None
    ctx.llm.temperature_supported = True
    assert ctx.call_llm("hi", idempotency_key="b", temperature=0.5)["temperature_forwarded"] == 0.5
    assert len(ctx.llm.calls) == 2


def test_internal_typeerror_never_retries_temperature_call():
    class Broken(SamplingMock):
        def complete(self, prompt, *, max_tokens=64, system=None, temperature=None):
            super().complete(prompt, max_tokens=max_tokens, system=system, temperature=temperature)
            raise TypeError("internal provider error")

    ctx = context(Broken())
    with pytest.raises(TypeError):
        ctx.call_llm("hi", idempotency_key="a", temperature=0.5)
    assert len(ctx.llm.calls) == 1


def test_temperature_validation_before_provider_call():
    ctx = context(SamplingMock("never"))
    with pytest.raises(ValueError):
        ctx.call_llm("hi", idempotency_key="a", temperature=float("nan"))
    assert not ctx.llm.calls


@pytest.mark.parametrize("api", ["openai-completions", "anthropic-messages"])
def test_real_provider_payload_opt_in_and_default_unchanged(api):
    captured = []

    def transport(url, headers, body, timeout):
        captured.append(body)
        payload = {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 2, "completion_tokens": 1}}
        if api == "anthropic-messages":
            payload = {"content": [{"type": "text", "text": "ok"}], "usage": {"input_tokens": 2, "output_tokens": 1}}
        return 200, payload

    cfg = ProviderConfig("custom", api, "https://example.invalid", "K", "m", temperature_supported=True)
    llm = RealLLM(cfg, "test", transport=transport)
    assert llm.complete("hi") == "ok" and "temperature" not in captured[-1]
    assert llm.complete("hi", temperature=0.35) == "ok" and captured[-1]["temperature"] == 0.35
    assert llm.calls[-1]["temperature_sent"] == 0.35


@pytest.mark.parametrize("thinking", ["enabled", None, "disabled"])
def test_official_deepseek_thinking_mode_not_silently_changed(thinking):
    captured = []

    def transport(url, headers, body, timeout):
        captured.append(body)
        return 200, {"choices": [{"message": {"content": "ok"}}]}

    cfg = ProviderConfig(
        "deepseek",
        "openai-completions",
        "https://api.deepseek.com",
        "K",
        "deepseek-flash",
        thinking=thinking,
        temperature_supported=True,
    )
    llm = RealLLM(cfg, "test", transport=transport)
    llm.complete("hi", temperature=0.45)
    assert ("temperature" in captured[-1]) == (thinking == "disabled")
    assert captured[-1].get("thinking") == ({"type": thinking} if thinking else None)


def test_capability_auto_and_custom_provider_opt_in():
    assert provider_from_env({"CGK_LLM_BACKEND": "ollama"}).temperature_supported
    assert provider_from_env({"CGK_LLM_BACKEND": "deepseek"}).temperature_supported
    assert not provider_from_env(
        {"CGK_LLM_BACKEND": "deepseek", "CGK_DEEPSEEK_THINKING": "enabled"}
    ).temperature_supported
    assert not provider_from_env({"CGK_LLM_BACKEND": "open-design"}).temperature_supported
    assert provider_from_env(
        {"CGK_LLM_BACKEND": "open-design", "CGK_LLM_TEMPERATURE_SUPPORT": "enabled"}
    ).temperature_supported
    with pytest.raises(ValueError):
        provider_from_env({"CGK_LLM_TEMPERATURE_SUPPORT": "guess"})


def test_dialogue_policy_one_call_and_no_policy_compatibility():
    rel = make("这份疲惫可以先说说。")
    out = rel.converse(user_message="我觉得有点委屈。", learn_unknown=False)
    assert out["llm_calls"] == 1
    assert out["generation_control"]["initial"] == {"reason": "gentle", "requested": 0.35, "forwarded": 0.35}
    assert out["generation_control"]["revision_tokens"] == {"in": 0, "out": 0}
    assert rel.ctx.llm.calls[0]["temperature"] == 0.35
    normal = RelationLayer(context(SamplingMock("好。")))
    out = normal.converse(user_message="我好累。", learn_unknown=False)
    assert out["generation_control"] is None
    assert normal.ctx.llm.calls[0]["temperature"] is None


def test_opt_in_economy_limits_optional_revision_and_never_critical():
    rel = make("加油！", "等结果时心里悬着。", "加油！", "我也经历过类似的事。", "准备了很久，确实不容易。")
    a = rel.converse(user_message="我很紧张。", learn_unknown=False)
    assert a["llm_calls"] == 2 and a["llm_retry_kind"] == "optional"
    assert a["generation_control"]["revision"]["forwarded"] == 0.2
    assert a["generation_control"]["revision_tokens"]["in"] > 0
    b = rel.converse(user_message="我对下一场面试很担心。", learn_unknown=False)
    assert b["revision"] == "cost_deferred" and b["llm_calls"] == 1
    assert b["generation_control"]["optional_gate"] == "count_limit"
    c = rel.converse(user_message="我昨天面试没通过，很失落。", learn_unknown=False)
    assert c["revision"] == "role_repaired" and c["llm_calls"] == 2
    assert c["generation_control"]["revision"]["forwarded"] == 0.1


def test_cost_share_gate_and_legacy_window():
    p = DialogueGenerationPolicy(max_optional_revisions=3)
    known = {
        "retry_kind": "optional",
        "model_calls": 2,
        "input_tokens": 90,
        "output_tokens": 10,
        "revision_input_tokens": 40,
        "revision_output_tokens": 5,
    }
    assert p.optional_allowed([known]) == (False, "observed_share_limit")
    legacy = {key: value for key, value in known.items() if not key.startswith("revision_")}
    assert p.optional_allowed([legacy]) == (False, "observed_share_limit")
    assert p.optional_allowed([known] + [{"retry_kind": "none", "input_tokens": 500}] * 16) == (True, "allowed")
    assert DialogueGenerationPolicy(max_optional_share=0).optional_allowed([]) == (False, "observed_share_limit")


def test_revision_token_persistence_and_malformed_rejected():
    window = OutcomeWindow()
    window.record(
        "r",
        "hurt",
        set(),
        repaired=True,
        model_calls=2,
        input_tokens=100,
        output_tokens=20,
        retry_kind="optional",
        revision_input_tokens=40,
        revision_output_tokens=10,
    )
    restored = OutcomeWindow.restore(window.rows)
    result = restored.summary({})
    assert result["optional_revision_tokens"] == 50 and result["optional_revision_token_share"] == 0.4167
    row = window.rows["r"]
    del row["revision_input_tokens"]
    del row["revision_output_tokens"]
    assert OutcomeWindow.restore(window.rows).summary({})["optional_revision_tokens"] is None
    row["revision_input_tokens"], row["revision_output_tokens"] = 101, 0
    with pytest.raises(ValueError):
        OutcomeWindow.restore(window.rows)


def test_private_economy_avoids_optional_retry_without_storing_window():
    rel = make("加油！", "备用回答。")
    rel.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    out = rel.converse(user_message="我特别担心。", learn_unknown=False)
    assert out["llm_calls"] == 1
    assert out["generation_control"]["optional_gate"] == "private_no_window"
    assert not rel.dialogue.outcomes.rows


def test_guarded_facts_and_zero_call_recall_keep_behavior():
    rel = make("周一上午9点开会。")
    out = rel.converse(user_message="我很紧张，会议时间是什么？", learn_unknown=False)
    assert "周一上午9点" in out["text"] and out["llm_calls"] == 1
    assert out["generation_control"]["initial"]["requested"] == 0.1
    out = rel.converse(user_message="请原样重复：上午9点开会。", learn_unknown=False)
    assert out["text"] == "上午9点开会。" and out["llm_calls"] == 0


def test_dedupe_only_equal_fixed_clauses():
    assert compact_fixed_guidance("先听。保留事实。", "先听。", "回应细节。") == "先听。保留事实。回应细节。"


def test_adaptive_ceiling():
    policy = DialogueGenerationPolicy(adaptive_limits=True)
    rel = RelationLayer(context(SamplingMock("你好呀！")), generation_policy=policy)
    out = rel.converse(user_message="你好", learn_unknown=False)
    assert rel.ctx.llm.calls[0]["max_tokens"] == out["generation_control"]["output_limit"] == 64
    assert policy.output_limit("你好", 32) == 32
    assert policy.output_limit("你好", 256, protected=True) == 256
    assert policy.output_limit("简短回答：请详细解释步骤", 256) == 256
    assert policy.output_limit("我有点累", 256, length="short") == 128
    assert policy.output_limit("我有点累", 256, length="full") == 256
    assert DialogueGenerationPolicy().output_limit("你好", 256) == 256
    from agh_cgk.insights.policy_trial import policy_digest

    assert policy_digest(policy) != policy_digest(DialogueGenerationPolicy())


def test_encoder_reuse_and_forgetting():
    calls = []

    def encoder(text):
        calls.append(text)
        return [1, 2]

    rel = make(semantic_encoder=encoder)
    prefix = "甲" * 800
    rel.semantic.similarity(prefix + "a", prefix + "b")
    assert calls == [prefix]
    rel.forget_observations()
    assert not rel.semantic._cache
    rel.semantic.similarity("abc", "def")
    rel.semantic.encoder = lambda s: [1, 0] if s == "abc" else [0, 1]
    assert rel.semantic.similarity("abc", "def") == 0


@pytest.mark.parametrize("enabled,calls", [(True, 1), (False, 2)])
def test_routine_greeting(enabled, calls):
    rel = RelationLayer(
        context(SamplingMock("早安！", "早上好。")), generation_policy=DialogueGenerationPolicy(adaptive_limits=enabled)
    )
    rel.quality._recent_replies = ["早安！", "早安！"]
    out = rel.converse(user_message="你好", learn_unknown=False)
    assert out["llm_calls"] == calls
    if enabled:
        assert out["generation_control"]["optional_gate"] == "routine_greeting"


def test_transition_does_not_infer_causation():
    from agh_cgk.user_relation.continuity import SCENES, transition_hint

    prior = {"prior_scene": SCENES["anxiety"]}
    assert "原因" in transition_hint(prior, "我今天好累", "fatigue")
    assert not transition_hint(prior, "我今天好累，别记", "fatigue")
