"""Capability attenuation for UpdateLease (Biscuit / macaroon style).

An attenuated lease is a strict subset of its parent: narrower scope set, no
larger max_change, no later expiry, and optionally extra caveats (required
checks or specific candidate refs). Attenuation can only reduce authority; it
can never add scope, extend TTL or increase limits. Each step records its
parent's digest so a chain is offline-verifiable.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..adapters.agh_adapter import sha256_hex

_TIER_ORDER = {"T0": 0, "T1": 1, "T2": 2}


class AttenuationDenied(Exception):
    def __init__(self, reason: str, code: str = "attenuation_denied") -> None:
        super().__init__(reason)
        self.reason = reason
        self.code = code


def _fields(cap: Capability) -> dict[str, Any]:
    return {
        "scopes": list(cap.scopes),
        "max_artifacts": cap.max_artifacts,
        "max_diff_lines": cap.max_diff_lines,
        "expires_at_ms": cap.expires_at_ms,
        "candidate_refs": list(cap.candidate_refs),
        "required_checks": list(cap.required_checks),
        "tier": cap.tier,
    }


@dataclass(frozen=True)
class Capability:
    scopes: tuple[str, ...]
    max_artifacts: int
    max_diff_lines: int
    expires_at_ms: int
    candidate_refs: tuple[str, ...] = ()  # empty = any ref within scope
    required_checks: tuple[str, ...] = ()  # e.g. ("replay", "diversity")
    tier: str = "T1"
    parent_digest: str = ""  # root is empty
    depth: int = 0

    def digest(self) -> str:
        return sha256_hex({**_fields(self), "parent": self.parent_digest, "depth": self.depth})

    def contains(self, child: Capability) -> bool:
        """True when child does not exceed self on any dimension."""
        if not set(child.scopes).issubset(set(self.scopes)):
            return False
        if child.max_artifacts > self.max_artifacts or child.max_diff_lines > self.max_diff_lines:
            return False
        if child.expires_at_ms > self.expires_at_ms:
            return False
        if self.candidate_refs and not set(child.candidate_refs).issubset(set(self.candidate_refs)):
            return False
        if not set(self.required_checks).issubset(set(child.required_checks)):
            return False
        if child.tier not in _TIER_ORDER or self.tier not in _TIER_ORDER:
            return False
        return _TIER_ORDER[child.tier] <= _TIER_ORDER[self.tier]

    def to_dict(self) -> dict[str, Any]:
        return {**_fields(self), "parent_digest": self.parent_digest, "depth": self.depth, "digest": self.digest()}


def root_capability(
    *,
    scopes: tuple[str, ...],
    max_artifacts: int,
    max_diff_lines: int,
    expires_at_ms: int,
    candidate_refs: tuple[str, ...] = (),
    required_checks: tuple[str, ...] = (),
    tier: str = "T1",
) -> Capability:
    return Capability(
        scopes=tuple(scopes),
        max_artifacts=int(max_artifacts),
        max_diff_lines=int(max_diff_lines),
        expires_at_ms=int(expires_at_ms),
        candidate_refs=tuple(candidate_refs),
        required_checks=tuple(required_checks),
        tier=tier,
        parent_digest="",
        depth=0,
    )


def attenuate(
    parent: Capability,
    *,
    scopes: tuple[str, ...] | None = None,
    max_artifacts: int | None = None,
    max_diff_lines: int | None = None,
    expires_at_ms: int | None = None,
    candidate_refs: tuple[str, ...] | None = None,
    add_checks: tuple[str, ...] = (),
    tier: str | None = None,
) -> Capability:
    child = Capability(
        scopes=tuple(scopes) if scopes is not None else parent.scopes,
        max_artifacts=int(max_artifacts) if max_artifacts is not None else parent.max_artifacts,
        max_diff_lines=int(max_diff_lines) if max_diff_lines is not None else parent.max_diff_lines,
        expires_at_ms=int(expires_at_ms) if expires_at_ms is not None else parent.expires_at_ms,
        candidate_refs=tuple(candidate_refs) if candidate_refs is not None else parent.candidate_refs,
        required_checks=tuple(dict.fromkeys((*parent.required_checks, *add_checks))),
        tier=tier or parent.tier,
        parent_digest="",
        depth=parent.depth + 1,
    )
    if not parent.contains(child):
        raise AttenuationDenied("attenuation may not widen parent capability", "widen_denied")
    if _fields(child) == _fields(parent):
        raise AttenuationDenied("attenuation must narrow at least one dimension", "no_narrowing")
    return Capability(
        scopes=child.scopes,
        max_artifacts=child.max_artifacts,
        max_diff_lines=child.max_diff_lines,
        expires_at_ms=child.expires_at_ms,
        candidate_refs=child.candidate_refs,
        required_checks=child.required_checks,
        tier=child.tier,
        parent_digest=parent.digest(),
        depth=parent.depth + 1,
    )


def verify_chain(chain: list[Capability]) -> bool:
    """Recompute each step's digest and containment proof; no silent gaps."""
    if not chain:
        return False
    root = chain[0]
    if root.depth != 0 or root.parent_digest != "":
        return False
    for index in range(1, len(chain)):
        parent = chain[index - 1]
        child = chain[index]
        if child.depth != parent.depth + 1:
            return False
        if child.parent_digest != parent.digest():
            return False
        if not parent.contains(child):
            return False
        if _fields(child) == _fields(parent):
            return False
    return True
