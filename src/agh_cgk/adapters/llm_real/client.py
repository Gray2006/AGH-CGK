"""Real LLM client over stdlib urllib. Records real token usage for calibration."""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from ..llm import MockLLM
from ..sampling import validate_temperature
from .config import ProviderConfig, provider_from_env


class LLMError(Exception):
    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class QuotaExceeded(LLMError):
    """Further retries require a change to the account quota."""


@dataclass
class UsageRecord:
    provider: str
    model: str
    tokens_in: int
    tokens_out: int
    latency_ms: int
    ok: bool
    error: str = ""
    cost_usd: float = 0.0
    truncated: bool = False


# Transport signature: (url, headers, body, timeout_s) -> (status, parsed_json)
Transport = Callable[[str, dict[str, str], dict[str, Any], float], tuple[int, dict[str, Any]]]


def urllib_transport(
    url: str, headers: dict[str, str], body: dict[str, Any], timeout_s: float
) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    request = urllib.request.Request(url, data=data, headers={**headers, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=timeout_s) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if url == "https://api.openai.com/v1/chat/completions":
            if exc.code == 429:
                # Only expose known codes. Provider messages may echo credentials.
                try:
                    payload = json.loads(exc.read(8192))
                except (ValueError, OSError):
                    payload = None
                error = payload.get("error") if isinstance(payload, dict) else None
                if isinstance(error, dict) and "insufficient_quota" in (error.get("code"), error.get("type")):
                    raise QuotaExceeded("OpenAI HTTP 429 (insufficient_quota)", status=429) from None
            raise LLMError(f"OpenAI HTTP {exc.code}", status=exc.code) from None
        detail = exc.read().decode("utf-8", "replace")[:400]
        raise LLMError(f"HTTP {exc.code}: {detail}", status=exc.code) from exc
    except Exception as exc:  # network/timeout
        raise LLMError(f"transport_error: {type(exc).__name__}: {exc}") from exc


def _extract_anthropic(payload: dict[str, Any]) -> tuple[str, int, int]:
    blocks = payload.get("content", []) or []
    text = "".join(str(b.get("text", "")) for b in blocks if isinstance(b, dict) and b.get("type") == "text")
    usage = payload.get("usage", {}) or {}
    tokens_in = int(usage.get("input_tokens", 0) or 0) + int(usage.get("cache_read_input_tokens", 0) or 0)
    tokens_out = int(usage.get("output_tokens", 0) or 0)
    return text, tokens_in, tokens_out


def _extract_openai(payload: dict[str, Any]) -> tuple[str, int, int]:
    choices = payload.get("choices", []) or []
    message = choices[0].get("message", {}) if choices else {}
    text = str(message.get("content", "") or "")
    usage = payload.get("usage", {}) or {}
    tokens_in = int(usage.get("prompt_tokens", 0) or 0)
    tokens_out = int(usage.get("completion_tokens", 0) or 0)
    return text, tokens_in, tokens_out


@dataclass
class RealLLM:
    """OpenAI-compatible or Anthropic-messages backend with usage accounting."""

    config: ProviderConfig
    api_key: str
    transport: Transport = urllib_transport
    usage: list[UsageRecord] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)
    max_retries: int = 2
    retry_sleep_s: float = 1.5

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None, *, transport: Transport = urllib_transport) -> RealLLM:
        env = dict(os.environ if environ is None else environ)
        config = provider_from_env(env)
        key = env.get(config.api_key_env, "")
        if not key and config.name != "ollama":
            raise LLMError(f"missing API key env var: {config.api_key_env}")
        max_retries = int(env.get("CGK_LLM_MAX_RETRIES", "2"))
        retry_sleep = float(env.get("CGK_LLM_RETRY_SLEEP", "1.5"))
        return cls(
            config=config,
            api_key=key or "ollama",
            transport=transport,
            max_retries=max_retries,
            retry_sleep_s=retry_sleep,
        )

    @property
    def temperature_supported(self) -> bool:
        # Official DeepSeek thinking or unspecified mode does not promise that
        # temperature has any effect. Never silently force a mode change.
        from urllib.parse import urlsplit

        official_deepseek = (
            self.config.name == "deepseek" and urlsplit(self.config.base_url).hostname == "api.deepseek.com"
        )
        return bool(
            self.config.temperature_supported
            and self.config.thinking != "enabled"
            and (not official_deepseek or self.config.thinking == "disabled")
        )

    def complete(
        self, prompt: str, *, max_tokens: int = 64, system: str | None = None, temperature: float | None = None
    ) -> str:
        temperature = validate_temperature(temperature)
        if self.config.api == "anthropic-messages":
            url = f"{self.config.base_url}/v1/messages"
            headers = {"x-api-key": self.api_key, "anthropic-version": "2023-06-01"}
            body: dict[str, Any] = {
                "model": self.config.model,
                "max_tokens": int(max_tokens),
                "messages": [{"role": "user", "content": prompt}],
            }
            if system:
                body["system"] = system
            extract = _extract_anthropic
        elif self.config.api == "openai-completions":
            url = f"{self.config.base_url}/chat/completions"
            headers = {"Authorization": f"Bearer {self.api_key}"}
            messages = [{"role": "user", "content": prompt}]
            if system:
                messages = [{"role": "system", "content": system}, *messages]
            body = {"model": self.config.model, "max_tokens": int(max_tokens), "messages": messages}
            if self.config.name == "openai":
                body["max_completion_tokens"] = body.pop("max_tokens")
                body["store"] = False
            if self.config.thinking is not None:
                if self.config.thinking not in ("enabled", "disabled"):
                    raise LLMError("invalid DeepSeek thinking mode")
                body["thinking"] = {"type": self.config.thinking}
            extract = _extract_openai
        else:
            raise LLMError(f"unsupported api: {self.config.api}")
        if temperature is not None and self.temperature_supported:
            body["temperature"] = temperature
        start = time.time()
        last_exc: LLMError | None = None
        text = ""
        tokens_in = tokens_out = 0
        for attempt in range(self.max_retries + 1):
            try:
                _status, payload = self.transport(url, headers, body, self.config.timeout_s)
                text, tokens_in, tokens_out = extract(payload)
                last_exc = None
                break
            except LLMError as exc:
                last_exc = exc
                # retry only transient failures: timeout/transport/429/5xx
                transient = exc.status is None or exc.status == 429 or exc.status >= 500
                if isinstance(exc, QuotaExceeded) or not transient or attempt == self.max_retries:
                    break
                time.sleep(self.retry_sleep_s * (attempt + 1))
        if last_exc is not None:
            self.usage.append(
                UsageRecord(
                    self.config.name, self.config.model, 0, 0, int((time.time() - start) * 1000), False, str(last_exc)
                )
            )
            raise last_exc
        latency_ms = int((time.time() - start) * 1000)
        cost_usd = (tokens_in + tokens_out) / 1000.0 * self.config.usd_per_1k_tokens
        record = UsageRecord(
            self.config.name, self.config.model, tokens_in, tokens_out, latency_ms, True, cost_usd=cost_usd
        )
        choices = payload.get("choices") or []
        record.truncated = (
            payload.get("stop_reason") == "max_tokens"
            if extract is _extract_anthropic
            else bool(choices and choices[0].get("finish_reason") == "length")
        )
        self.usage.append(record)
        self.calls.append(
            {
                "prompt_chars": len(prompt),
                "max_tokens": max_tokens,
                "usage": record,
                **({"temperature_sent": body["temperature"]} if "temperature" in body else {}),
            }
        )
        return text

    def last_usage(self) -> UsageRecord | None:
        return self.usage[-1] if self.usage else None

    def total_tokens(self) -> dict[str, int]:
        return {
            "in": sum(u.tokens_in for u in self.usage if u.ok),
            "out": sum(u.tokens_out for u in self.usage if u.ok),
            "calls": sum(1 for u in self.usage if u.ok),
            "failed": sum(1 for u in self.usage if not u.ok),
            "cost_usd": round(sum(u.cost_usd for u in self.usage if u.ok), 6),
        }


def from_env(environ: Mapping[str, str] | None = None) -> Any:
    """Return MockLLM unless CGK_REAL_LLM is enabled; never touches the network otherwise."""
    env = dict(os.environ if environ is None else environ)
    enabled = env.get("CGK_REAL_LLM", "").strip().lower() in ("1", "true", "yes", "on")
    if not enabled:
        return MockLLM()
    return RealLLM.from_env(env)
