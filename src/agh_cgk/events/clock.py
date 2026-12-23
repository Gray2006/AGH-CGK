"""Clocks. Tests use FakeClock so TTL and timestamps are deterministic."""

from __future__ import annotations

import time
from datetime import UTC, datetime


class Clock:
    def now_ms(self) -> int:
        raise NotImplementedError

    def now_iso(self) -> str:
        return datetime.fromtimestamp(self.now_ms() / 1000, tz=UTC).isoformat()


class SystemClock(Clock):
    def now_ms(self) -> int:
        return int(time.time() * 1000)


class FakeClock(Clock):
    """Manually advanced clock. Starts at a fixed instant to keep logs deterministic."""

    def __init__(self, start_ms: int = 1_800_000_000_000) -> None:
        self._ms = int(start_ms)

    def now_ms(self) -> int:
        return self._ms

    def advance(self, delta_ms: int) -> int:
        self._ms += int(delta_ms)
        return self._ms

    def set_ms(self, ms: int) -> None:
        self._ms = int(ms)
