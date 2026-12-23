"""Adapters: AGH dependency isolation + mock LLM, retrieval and QQ interfaces."""

from .agh_adapter import AGHAdapter
from .llm import MockLLM, RuleLLM
from .qq import MockQQ, QQMessage
from .retrieval import MockRetriever, RetrievalResult

__all__ = ["AGHAdapter", "MockLLM", "MockQQ", "MockRetriever", "QQMessage", "RetrievalResult", "RuleLLM"]
