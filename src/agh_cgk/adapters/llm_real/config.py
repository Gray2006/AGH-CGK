"""Provider presets for real LLM backends. Keys are resolved from env vars only."""

from __future__ import annotations

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class ProviderConfig:
    name: str
    api: str  # anthropic-messages | openai-completions
    base_url: str
    api_key_env: str
    model: str
    timeout_s: float = 90.0
    usd_per_1k_tokens: float = 0.0
    thinking: str | None = None  # optional documented DeepSeek chat-completions switch
    temperature_supported: bool = False  # opt-in for known compatible endpoints


PROVIDER_PRESETS: dict[str, ProviderConfig] = {
    "open-design": ProviderConfig(
        name="open-design",
        api="anthropic-messages",
        base_url="https://amr-link.open-design.ai",
        api_key_env="OPEN_DESIGN_API_KEY",
        model="deepseek-v4.1-flash",
    ),
    "openai": ProviderConfig(
        name="openai",
        api="openai-completions",
        base_url="https://api.openai.com/v1",
        api_key_env="OPENAI_API_KEY",
        model="gpt-4.1-mini",
    ),
    "deepseek": ProviderConfig(
        name="deepseek",
        api="openai-completions",
        base_url="https://api.deepseek.com",
        api_key_env="DEEPSEEK_API_KEY",
        model="deepseek-flash",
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
    api = environ.get("CGK_LLM_API", base.api)
    base_url = environ.get("CGK_LLM_BASE_URL", base.base_url).rstrip("/")
    model = environ.get("CGK_LLM_MODEL", base.model)
    if name == "openai" and (
        base_url != base.base_url
        or api != base.api
        or environ.get("CGK_LLM_API_KEY_ENV", base.api_key_env) != base.api_key_env
    ):
        raise ValueError("OpenAI preset requires the official endpoint and OPENAI_API_KEY")
    thinking = None
    if name == "deepseek" and api == "openai-completions":
        official = urlsplit(base_url).hostname == "api.deepseek.com"
        # The official legacy chat/reasoner endpoints were retired in 2026.
        default_mode = "enabled" if model == "deepseek-reasoner" else "disabled"
        if official and model in ("deepseek-chat", "deepseek-reasoner"):
            model = "deepseek-flash"
        configured = environ.get("CGK_DEEPSEEK_THINKING", default_mode if official else "auto").strip().lower()
        if configured not in ("enabled", "disabled", "auto"):
            raise ValueError("CGK_DEEPSEEK_THINKING must be enabled, disabled, or auto")
        thinking = None if configured == "auto" else configured
    support = environ.get("CGK_LLM_TEMPERATURE_SUPPORT", "auto").strip().lower()
    if support not in ("auto", "enabled", "disabled"):
        raise ValueError("CGK_LLM_TEMPERATURE_SUPPORT must be auto, enabled, or disabled")
    host = urlsplit(base_url).hostname
    known = (
        name == "deepseek" and api == "openai-completions" and host == "api.deepseek.com" and thinking == "disabled"
    ) or (name == "ollama" and api == "openai-completions" and host in ("127.0.0.1", "localhost", "::1", "ollama.com"))
    temperature_supported = known if support == "auto" else support == "enabled"
    return ProviderConfig(
        name=name,
        api=api,
        base_url=base_url,
        api_key_env=environ.get("CGK_LLM_API_KEY_ENV", base.api_key_env),
        model=model,
        thinking=thinking,
        temperature_supported=temperature_supported,
        timeout_s=float(environ.get("CGK_LLM_TIMEOUT_S", base.timeout_s)),
        usd_per_1k_tokens=float(environ.get("CGK_LLM_USD_PER_1K", base.usd_per_1k_tokens)),
    )
