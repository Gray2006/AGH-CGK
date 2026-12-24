"""Real LLM adapters (opt-in via CGK_REAL_LLM=1; never used in CI)."""

from .client import LLMError, RealLLM, UsageRecord, from_env
from .config import PROVIDER_PRESETS, ProviderConfig

__all__ = ["PROVIDER_PRESETS", "LLMError", "ProviderConfig", "RealLLM", "UsageRecord", "from_env"]
