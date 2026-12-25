"""Mock and rule-based LLM adapters. Tests never call real models or spend real tokens."""

from __future__ import annotations

from typing import Any


class MockLLM:
    """Deterministic prompt->response table. Unknown prompts return empty string."""

    def __init__(self, responses: dict[str, str] | None = None) -> None:
        self.responses = dict(responses or {})
        self.calls: list[dict[str, Any]] = []

    def complete(self, prompt: str, *, max_tokens: int = 64, system: str | None = None) -> str:
        self.calls.append({"prompt": prompt, "max_tokens": max_tokens, "system": system})
        return self.responses.get(prompt, "")


class RuleLLM(MockLLM):
    """Rules: responses matched by substring prefix."""

    def complete(self, prompt: str, *, max_tokens: int = 64, system: str | None = None) -> str:
        self.calls.append({"prompt": prompt, "max_tokens": max_tokens, "system": system})
        for key, value in self.responses.items():
            if prompt.startswith(key):
                return value
        return ""
