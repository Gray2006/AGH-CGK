"""Real LLM adapter tests using a fake transport: no network, no real tokens."""

from __future__ import annotations

import pytest

from agh_cgk.adapters.llm import MockLLM
from agh_cgk.adapters.llm_real import LLMError, RealLLM, from_env
from agh_cgk.adapters.llm_real.config import ProviderConfig, provider_from_env


def test_from_env_returns_mock_without_flag():
    llm = from_env({})
    assert isinstance(llm, MockLLM)


def test_from_env_enables_real_with_flag():
    llm = from_env({"CGK_REAL_LLM": "1", "CGK_LLM_BACKEND": "deepseek", "DEEPSEEK_API_KEY": "k"})
    assert isinstance(llm, RealLLM)
    assert llm.config.model == "deepseek-flash"
    assert llm.config.thinking == "disabled"


def test_missing_key_is_rejected_for_non_ollama():
    with pytest.raises(LLMError):
        RealLLM.from_env({"CGK_REAL_LLM": "1", "CGK_LLM_BACKEND": "deepseek"})


def test_unknown_backend_is_rejected():
    with pytest.raises(ValueError):
        provider_from_env({"CGK_LLM_BACKEND": "nope"})


def _fake_transport_openai(status, payload):
    calls = []

    def transport(url, headers, body, timeout):
        calls.append({"url": url, "headers": headers, "body": body})
        return status, payload

    return transport, calls


def test_openai_completions_extracts_usage_and_cost():
    transport, calls = _fake_transport_openai(
        200,
        {
            "choices": [{"message": {"content": "pong"}}],
            "usage": {"prompt_tokens": 12, "completion_tokens": 3},
        },
    )
    cfg = ProviderConfig(
        name="deepseek",
        api="openai-completions",
        base_url="https://x/v1",
        api_key_env="K",
        model="deepseek-chat",
        usd_per_1k_tokens=0.002,
    )
    llm = RealLLM(config=cfg, api_key="secret", transport=transport)
    text = llm.complete("hi", max_tokens=8)
    assert text == "pong"
    assert calls[0]["url"] == "https://x/v1/chat/completions"
    assert calls[0]["headers"]["Authorization"] == "Bearer secret"
    assert calls[0]["body"]["max_tokens"] == 8
    usage = llm.last_usage()
    assert usage.tokens_in == 12 and usage.tokens_out == 3 and usage.ok
    assert usage.cost_usd == pytest.approx((12 + 3) / 1000 * 0.002)
    assert llm.total_tokens()["in"] == 12


def test_anthropic_messages_extracts_text_and_cache_tokens():
    transport, calls = _fake_transport_openai(
        200,
        {
            "content": [{"type": "thinking", "thinking": "x"}, {"type": "text", "text": "pong"}],
            "usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "output_tokens": 4},
        },
    )
    cfg = ProviderConfig(
        name="od", api="anthropic-messages", base_url="https://amr.example", api_key_env="K", model="m"
    )
    llm = RealLLM(config=cfg, api_key="k", transport=transport)
    assert llm.complete("hi", max_tokens=4) == "pong"
    assert calls[0]["url"] == "https://amr.example/v1/messages"
    assert calls[0]["headers"]["x-api-key"] == "k"
    usage = llm.last_usage()
    assert usage.tokens_in == 15 and usage.tokens_out == 4


def test_transient_error_is_retried_then_succeeds():
    attempts = {"n": 0}

    def transport(url, headers, body, timeout):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise LLMError("timeout", status=None)
        return 200, {"choices": [{"message": {"content": "ok"}}], "usage": {"prompt_tokens": 1, "completion_tokens": 1}}

    cfg = ProviderConfig(name="x", api="openai-completions", base_url="https://x", api_key_env="K", model="m")
    llm = RealLLM(config=cfg, api_key="k", transport=transport, max_retries=2, retry_sleep_s=0.0)
    assert llm.complete("q", max_tokens=4) == "ok"
    assert attempts["n"] == 2
    assert llm.total_tokens()["failed"] == 0


def test_auth_error_is_not_retried():
    attempts = {"n": 0}

    def transport(url, headers, body, timeout):
        attempts["n"] += 1
        raise LLMError("HTTP 401", status=401)

    cfg = ProviderConfig(name="x", api="openai-completions", base_url="https://x", api_key_env="K", model="m")
    llm = RealLLM(config=cfg, api_key="k", transport=transport, max_retries=2, retry_sleep_s=0.0)
    with pytest.raises(LLMError):
        llm.complete("q", max_tokens=4)
    assert attempts["n"] == 1
    assert llm.total_tokens()["failed"] == 1


def test_real_llm_can_be_injected_into_context_and_calibrates(tmp_path):
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.loop import CGKContext

    def transport(url, headers, body, timeout):
        return 200, {
            "choices": [{"message": {"content": "pong"}}],
            "usage": {"prompt_tokens": 30, "completion_tokens": 5},
        }

    cfg = ProviderConfig(name="fake", api="openai-completions", base_url="https://x", api_key_env="K", model="m")
    ctx = CGKContext(clock=FakeClock())
    ctx.llm = RealLLM(config=cfg, api_key="k", transport=transport)
    res = ctx.call_llm("hi", max_tokens=8, idempotency_key="k1")
    assert res["text"] == "pong"
    assert res["tokens_in"] == 30 and res["tokens_out"] == 5
    assert any(e.event_type == "budget.calibration" for e in ctx.store.events)
    assert ctx.estimator.samples("execution", "m", "default") == 1


def test_mock_llm_call_through_context_uses_local_token_estimate():
    from agh_cgk.adapters.llm import MockLLM
    from agh_cgk.events.clock import FakeClock
    from agh_cgk.loop import CGKContext

    ctx = CGKContext(clock=FakeClock())
    ctx.llm = MockLLM({"hi": "hello there"})
    res = ctx.call_llm("hi", max_tokens=8, idempotency_key="k1")
    assert res["text"] == "hello there"
    assert res["tokens_in"] > 0 and res["tokens_out"] > 0
    assert ctx.adapter.spent("execution").compute_units >= 1


def test_estimator_cold_start_matches_real_run_order_of_magnitude():
    from agh_cgk.ledger_adapter import BudgetEstimator

    e = BudgetEstimator().estimate(purpose="execution", model="deepseek-v4.1-flash", task_type="hypothesis_verdict")
    # calibrated cold start: real verdict calls were 159-197 tokens
    assert 120 <= e.total_tokens <= 320
    assert e.cold_start is True


def test_official_deepseek_thinking_switch_and_private_reasoning_exclusion():
    transport, calls = _fake_transport_openai(
        200,
        {
            "choices": [{"message": {"content": "最终答案", "reasoning_content": "内部推理不可返回"}}],
            "usage": {
                "prompt_tokens": 30,
                "completion_tokens": 90,
                "completion_tokens_details": {"reasoning_tokens": 80},
            },
        },
    )
    environment = {"CGK_LLM_BACKEND": "deepseek", "DEEPSEEK_API_KEY": "placeholder"}
    llm = RealLLM.from_env(environment, transport=transport)
    assert llm.complete("你好", max_tokens=96) == "最终答案"
    assert calls[0]["url"] == "https://api.deepseek.com/chat/completions"
    assert calls[0]["body"]["model"] == "deepseek-flash"
    assert calls[0]["body"]["thinking"] == {"type": "disabled"}
    assert llm.last_usage().tokens_out == 90
    llm = RealLLM.from_env(
        {**environment, "CGK_LLM_MODEL": "deepseek-v4-pro", "CGK_DEEPSEEK_THINKING": "enabled"}, transport=transport
    )
    llm.complete("研究", max_tokens=256)
    assert calls[1]["body"]["thinking"] == {"type": "enabled"}
    assert calls[1]["body"]["model"] == "deepseek-v4-pro"


def test_legacy_official_names_migrate_but_custom_compatible_endpoint_stays_intact():
    cfg = provider_from_env({"CGK_LLM_MODEL": "deepseek-reasoner"})
    assert cfg.model == "deepseek-flash" and cfg.thinking == "enabled"
    assert provider_from_env({"CGK_LLM_MODEL": "deepseek-chat"}).thinking == "disabled"
    cfg = provider_from_env({"CGK_LLM_BASE_URL": "https://custom.example/v1", "CGK_LLM_MODEL": "deepseek-chat"})
    assert cfg.model == "deepseek-chat" and cfg.thinking is None
    with pytest.raises(ValueError):
        provider_from_env({"CGK_DEEPSEEK_THINKING": "invalid"})
