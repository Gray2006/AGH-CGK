"""Explicit adaptive notebook count selector, frozen from the Phase 3 evidence."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from threading import Lock

from .native_memory import MemoryBackendStatus, MemoryCountAttempt, NativeMemoryBackend

POLICY_ID = "cgk.notebook.dense-optin/1"
# Deliberately narrow: the previous measured dense fixture was 64x196 and
# the short path was not qualified. Do not expand this range by runtime tuning.
DENSE_ROWS = 64
MIN_ROW_CHARS = 180
MAX_ROW_CHARS = 200
MIN_QUERY_CHARS = 12
MAX_QUERY_CHARS = 20

FAULTS = frozenset(
    {
        MemoryBackendStatus.UNAVAILABLE,
        MemoryBackendStatus.INVALID_SCHEMA,
        MemoryBackendStatus.NATIVE_ERROR,
        MemoryBackendStatus.INVALID_RESULT,
    }
)


@dataclass(frozen=True)
class AdaptiveMemoryTelemetry:
    policy_id: str
    python_ineligible: int
    python_latched: int
    native_attempts: int
    native_successes: int
    native_fallbacks: int
    fault_latches: int
    explicit_resets: int
    fault: MemoryBackendStatus | None


class AdaptiveMemoryBackend:
    """Process-local opt-in selector.

    Python remains authoritative outside the frozen dense envelope, after a
    native refusal, or after a latched fault. No extension import on construction
    or a small query. Faults are scoped to this backend instance and rearmed only
    by an explicit reset. No input, result, memory, event or database is retained.
    Python-call failures may fall back; native process crashes cannot be caught.
    """

    def __init__(self, *, native_factory: Callable[[], NativeMemoryBackend] | None = None):
        self._factory = native_factory if native_factory is not None else NativeMemoryBackend
        self._native: NativeMemoryBackend | None = None
        self._fault: MemoryBackendStatus | None = None
        self._lock = Lock()
        self._python_ineligible = 0
        self._python_latched = 0
        self._native_attempts = 0
        self._native_successes = 0
        self._native_fallbacks = 0
        self._fault_latches = 0
        self._explicit_resets = 0

    @staticmethod
    def eligible(query, rows) -> bool:
        # O(1) for small/ineligible query shapes, then at most 64 length/type
        # checks. No content inspection, casefold, regex, encoding or I/O.
        return (
            type(query) is str
            and MIN_QUERY_CHARS <= len(query) <= MAX_QUERY_CHARS
            and type(rows) is list
            and len(rows) == DENSE_ROWS
            and all(type(row) is str and MIN_ROW_CHARS <= len(row) <= MAX_ROW_CHARS for row in rows)
        )

    def telemetry(self) -> AdaptiveMemoryTelemetry:
        with self._lock:
            return AdaptiveMemoryTelemetry(
                POLICY_ID,
                self._python_ineligible,
                self._python_latched,
                self._native_attempts,
                self._native_successes,
                self._native_fallbacks,
                self._fault_latches,
                self._explicit_resets,
                self._fault,
            )

    def reset_fault(self) -> None:
        """Explicit operator rearm; lifetime aggregate counters remain visible."""
        with self._lock:
            self._native = None
            self._fault = None
            self._explicit_resets += 1

    def _fallback(self, status: MemoryBackendStatus) -> MemoryCountAttempt:
        self._native_fallbacks += 1
        if status in FAULTS:
            self._fault = status
            self._native = None
            self._fault_latches += 1
        return MemoryCountAttempt(status)

    def measure(self, query, rows) -> MemoryCountAttempt:
        eligible = self.eligible(query, rows)
        # A small query only updates a counter. Eligible calls serialize their
        # pure native count operation so a fault and the disablement are atomic;
        # no vector/model call or database transaction is performed by this lock.
        with self._lock:
            if not eligible:
                self._python_ineligible += 1
                return MemoryCountAttempt(MemoryBackendStatus.PYTHON_INELIGIBLE)
            if self._fault is not None:
                self._python_latched += 1
                return MemoryCountAttempt(MemoryBackendStatus.PYTHON_LATCHED)
            self._native_attempts += 1
            try:
                if self._native is None:
                    backend = self._factory()
                    if not isinstance(backend, NativeMemoryBackend):
                        return self._fallback(MemoryBackendStatus.INVALID_SCHEMA)
                    self._native = backend
                attempt = self._native.measure(query, rows)
            except Exception:
                return self._fallback(MemoryBackendStatus.NATIVE_ERROR)
            if type(attempt) is not MemoryCountAttempt or not isinstance(attempt.status, MemoryBackendStatus):
                return self._fallback(MemoryBackendStatus.INVALID_RESULT)
            if attempt.status is MemoryBackendStatus.NATIVE:
                # Underlying adapter checks all integers/schema/bounds. Guard
                # the count-only interface and cardinality at this boundary.
                if type(attempt.counts) is not tuple or len(attempt.counts) != len(rows):
                    return self._fallback(MemoryBackendStatus.INVALID_RESULT)
                self._native_successes += 1
                return attempt
            if attempt.status not in (
                *FAULTS,
                MemoryBackendStatus.UNSUPPORTED_INPUT,
                MemoryBackendStatus.TOO_SMALL,
            ) or attempt.counts is not None:
                return self._fallback(MemoryBackendStatus.INVALID_RESULT)
            return self._fallback(attempt.status)
