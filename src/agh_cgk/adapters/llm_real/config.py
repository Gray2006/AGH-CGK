"""Provider presets for real LLM backends. Keys are resolved from env vars only."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api: str  # anthropic-messages | openai-completions
    base_url: str
    api_key_env: str
    model: str
    timeout_s: float = 90.0
    usd_per_1k_tokens: float = 0.0


PROVIDER_PRESETS: dict[str, ProviderConfig] = {
    "open-design": ProviderConfig(
        name="open-design",
        api="anthropic-messages",
        base_url="https://amr-link.open-design.ai",
        api_key_env="OPEN_DESIGN_API_KEY",
        model="deepseek-v4.1-flash",
    ),
    "deepseek": ProviderConfig(
        name="deepseek",
        api="openai-completions",
        base_url="https://api.deepseek.com/v1",
        api_key_env="DEEPSEEK_API_KEY",
        model="deepseek-chat",
    ),
    "ollama": ProviderConfig(
        name="ollama",
        api="openai-completions",
        base_url="http://127.0.0.1:11434/v1",
        api_key_env="OLLAMA_API_KEY",
        model="qwen2.5:7b",
    ),
}


def provider_from_env(environ: dict[str, str]) -> ProviderConfig:
    """Build a provider config from env; preset name via CGK_LLM_BACKEND."""
    name = environ.get("CGK_LLM_BACKEND", "deepseek").strip().lower()
    if name not in PROVIDER_PRESETS:
        raise ValueError(f"unknown CGK_LLM_BACKEND: {name}; expected one of {sorted(PROVIDER_PRESETS)}")
    base = PROVIDER_PRESETS[name]
    return ProviderConfig(
        name=name,
        api=environ.get("CGK_LLM_API", base.api),
        base_url=environ.get("CGK_LLM_BASE_URL", base.base_url).rstrip("/"),
        api_key_env=environ.get("CGK_LLM_API_KEY_ENV", base.api_key_env),
        model=environ.get("CGK_LLM_MODEL", base.model),
        timeout_s=float(environ.get("CGK_LLM_TIMEOUT_S", base.timeout_s)),
        usd_per_1k_tokens=float(environ.get("CGK_LLM_USD_PER_1K", base.usd_per_1k_tokens)),
    )
