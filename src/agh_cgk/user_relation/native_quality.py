"""Explicitly opt-in local lexical kernel; original Python diagnostics remain authoritative.

No extension is imported before construction. No text is retained or transmitted
by this adapter, no application state is touched, and no model is called.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from enum import StrEnum
from importlib import import_module
from types import ModuleType

MAX_TEXT_BYTES = 1_048_576
SCHEMA_VERSION = 1


class QualityBackendStatus(StrEnum):
    NATIVE = "native"
    UNAVAILABLE = "unavailable"
    INVALID_SCHEMA = "invalid_schema"
    UNSUPPORTED_INPUT = "unsupported_input"
    TOO_SMALL = "too_small"
    NATIVE_ERROR = "native_error"
    INVALID_RESULT = "invalid_result"


@dataclass(frozen=True)
class QualityAttempt:
    status: QualityBackendStatus
    metrics: tuple[float, float] | None = None


class NativeQualityBackend:
    """Optional in-process binding, with fail-open Python computation on refusal.

    ``min_chars`` is an explicit local tuning option, not a default change.
    ``module`` permits injection of a test binding. Only schema v1 is accepted.
    The separate ABI3 native module may be omitted entirely; construction then
    reports UNAVAILABLE and the checker uses its old Python functions.
    """

    def __init__(self, *, min_chars: int = 0, module: ModuleType | None = None) -> None:
        if type(min_chars) is not int or min_chars < 0:
            raise ValueError("min_chars must be a nonnegative integer")
        self.min_chars = min_chars
        self._module = None
        self._unavailable = QualityBackendStatus.UNAVAILABLE
        try:
            candidate = module if module is not None else import_module("_cgk_quality_native")
        except (ImportError, OSError):
            return
        if (
            type(getattr(candidate, "SCHEMA_VERSION", None)) is not int
            or candidate.SCHEMA_VERSION != SCHEMA_VERSION
            or not callable(getattr(candidate, "measure", None))
        ):
            self._unavailable = QualityBackendStatus.INVALID_SCHEMA
            return
        self._module = candidate

    def measure(self, query: str, reply: str, previous: list[str]) -> QualityAttempt:
        if self._module is None:
            return QualityAttempt(self._unavailable)
        if type(query) is not str or type(reply) is not str or type(previous) is not list:
            return QualityAttempt(QualityBackendStatus.UNSUPPORTED_INPUT)
        prior = previous[-3:]
        if any(type(text) is not str for text in prior):
            return QualityAttempt(QualityBackendStatus.UNSUPPORTED_INPUT)
        if len(query) + len(reply) + sum(map(len, prior)) < self.min_chars:
            return QualityAttempt(QualityBackendStatus.TOO_SMALL)
        fields = (query, reply, *prior)
        # Short strings always fit in UTF-8 byte bound; large strings get a
        # cheap character bound first. PyO3 and the Rust kernel independently
        # reject non-scalar strings and oversized encoded fields.
        if any(len(text) > MAX_TEXT_BYTES for text in fields):
            return QualityAttempt(QualityBackendStatus.UNSUPPORTED_INPUT)
        try:
            result = self._module.measure(query, reply.lower(), reply, prior)
        except (UnicodeError, ValueError):
            return QualityAttempt(QualityBackendStatus.UNSUPPORTED_INPUT)
        except Exception:
            # Do not disclose user text or exception payload in diagnostics.
            return QualityAttempt(QualityBackendStatus.NATIVE_ERROR)
        if (
            type(result) is not tuple
            or len(result) != 2
            or any(type(number) is not float or not math.isfinite(number) or not 0 <= number <= 1 for number in result)
        ):
            return QualityAttempt(QualityBackendStatus.INVALID_RESULT)
        return QualityAttempt(QualityBackendStatus.NATIVE, result)
