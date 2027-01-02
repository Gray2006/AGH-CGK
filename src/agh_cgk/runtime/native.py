"""Explicit optional Rust bridge. Python remains the default route selector."""

import ctypes as c
from pathlib import Path

from .routing import choose_route, validate_routes


class _Row(c.Structure):
    _fields_ = [(n, c.c_uint64) for n in ("tokens", "latency", "tier", "quality", "eligible", "name_rank")]


class NativeRouter:
    def __init__(self, trusted_library: Path | None = None):
        self._choose = None
        if trusted_library is not None:
            # Only a host-selected, trusted compiled library, never a user/model URI.
            try:
                lib = c.CDLL(str(Path(trusted_library).resolve(strict=True)))
                lib.cgk_scheduler_abi_version.restype = c.c_uint32
                if lib.cgk_scheduler_abi_version() == 1:
                    func = lib.cgk_choose
                    func.argtypes = (c.POINTER(_Row), c.c_size_t, c.c_uint64, c.c_uint64, c.c_uint64)
                    func.restype = c.c_int64
                    self._choose = func
            except (OSError, AttributeError):
                pass

    @property
    def available(self):
        return self._choose is not None

    def choose(self, routes, *, minimum_quality, budget, deadline_ms):
        rows = validate_routes(routes, minimum_quality, budget, deadline_ms)
        if not self.available or len(rows) > 1_000_000:
            return choose_route(rows, minimum_quality=minimum_quality, budget=budget, deadline_ms=deadline_ms)
        ranks = {name: i for i, name in enumerate(sorted(r.name for r in rows))}
        buf = (_Row * len(rows))(
            *(
                _Row(r.tokens, r.latency_ms, r.tier, r.quality, int(r.evidence_ok and r.authorized), ranks[r.name])
                for r in rows
            )
        )
        idx = self._choose(buf, len(rows), minimum_quality, budget, deadline_ms)
        if idx == -1:
            return None
        if not 0 <= idx < len(rows):
            raise RuntimeError("native route kernel returned invalid result")
        return rows[idx]
