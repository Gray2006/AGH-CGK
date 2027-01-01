"""Optional lexical count kernel for explicit notebook recall (no retained state)."""
from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from importlib import import_module
from types import ModuleType
from typing import Protocol

SCHEMA_VERSION = 1
MAX_ROWS = 64
MAX_CHARS = 200
MAX_FOLDED_CHARS = 600


class MemoryBackendStatus(StrEnum):
    NATIVE = "native"
    UNAVAILABLE = "unavailable"
    INVALID_SCHEMA = "invalid_schema"
    UNSUPPORTED_INPUT = "unsupported_input"
    TOO_SMALL = "too_small"
    NATIVE_ERROR = "native_error"
    INVALID_RESULT = "invalid_result"
    PYTHON_INELIGIBLE = "python_ineligible"
    PYTHON_LATCHED = "python_latched"


@dataclass(frozen=True)
class MemoryCountAttempt:
    status: MemoryBackendStatus
    # None for direct casefold-substring rows, otherwise exact pair overlap.
    # A None value for the entire tuple means fallback to original Python.
    counts: tuple[int | None, ...] | None = None
    denominator_pairs: int = 0


class NotebookLexicalBackend(Protocol):
    """A count-only backend; None counts requires the authoritative Python path."""

    def measure(self, query, rows) -> MemoryCountAttempt: ...


class NativeMemoryBackend:
    """Explicit local opt-in, never imports the extension on the default route.

    Python owns Unicode casefold, word segmentation and substring semantics.
    The native function receives bounded prepared word lists and returns only
    integer pair counts aligned with non-exact rows. No memory or query is
    retained, no model is called, and no recall/admission policy is delegated.
    """

    def __init__(self, *, min_rows: int = 0, module: ModuleType | None = None):
        if type(min_rows) is not int or min_rows < 0:
            raise ValueError("min_rows must be a nonnegative integer")
        self.min_rows = min_rows
        self._module = None
        self._unavailable = MemoryBackendStatus.UNAVAILABLE
        try:
            candidate = module if module is not None else import_module("_cgk_memory_native")
        except (ImportError, OSError):
            return
        except Exception:
            self._unavailable = MemoryBackendStatus.NATIVE_ERROR
            return
        if (
            type(getattr(candidate, "SCHEMA_VERSION", None)) is not int
            or candidate.SCHEMA_VERSION != SCHEMA_VERSION
            or not callable(getattr(candidate, "counts", None))
        ):
            self._unavailable = MemoryBackendStatus.INVALID_SCHEMA
            return
        self._module = candidate

    def measure(self, query, rows) -> MemoryCountAttempt:
        if self._module is None:
            return MemoryCountAttempt(self._unavailable)
        if (
            type(query) is not str
            or type(rows) is not list
            or len(query) > MAX_CHARS
            or len(rows) > MAX_ROWS
            or any(type(row) is not str or len(row) > MAX_CHARS for row in rows)
        ):
            return MemoryCountAttempt(MemoryBackendStatus.UNSUPPORTED_INPUT)
        if len(rows) < self.min_rows:
            return MemoryCountAttempt(MemoryBackendStatus.TOO_SMALL)
        needle = query.casefold()
        folded = [row.casefold() for row in rows]
        if len(needle) > MAX_FOLDED_CHARS or any(len(row) > MAX_FOLDED_CHARS for row in folded):
            return MemoryCountAttempt(MemoryBackendStatus.UNSUPPORTED_INPUT)
        direct = [needle in row for row in folded]
        # Preserve exact Python \\w semantics (Unicode alphanumeric + underscore)
        # rather than approximating casefold or token character classes in Rust.
        words = re.findall(r"\w+", needle)
        candidates = [re.findall(r"\w+", row) for row, exact in zip(folded, direct, strict=True) if not exact]
        try:
            result = self._module.counts(words, candidates)
        except (ValueError, UnicodeError):
            return MemoryCountAttempt(MemoryBackendStatus.UNSUPPORTED_INPUT)
        except Exception:
            return MemoryCountAttempt(MemoryBackendStatus.NATIVE_ERROR)
        if (
            type(result) is not tuple
            or len(result) != 2
            or type(result[0]) is not int
            or not 0 <= result[0] <= MAX_FOLDED_CHARS
            or type(result[1]) is not list
            or len(result[1]) != len(candidates)
            or any(type(value) is not int or not 0 <= value <= result[0] for value in result[1])
        ):
            return MemoryCountAttempt(MemoryBackendStatus.INVALID_RESULT)
        values = iter(result[1])
        counts = tuple(None if exact else next(values) for exact in direct)
        return MemoryCountAttempt(MemoryBackendStatus.NATIVE, counts, result[0])
