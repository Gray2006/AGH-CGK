"""Small, provider-neutral temperature admission helper.

The portable range intentionally excludes provider-specific high temperatures.
No retries, prompts or models are introduced by this module.
"""

from __future__ import annotations

import math


def validate_temperature(value: float | None) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("temperature must be a finite number in 0..1 or None")
    value = float(value)
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("temperature must be a finite number in 0..1 or None")
    return value
