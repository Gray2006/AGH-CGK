"""Opt-in deterministic renderer of caller-verified progress facts, never inferred."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass

from .progress_preferences import HINTS, SCOPES, restore


@dataclass(frozen=True, slots=True)
class HostProgressFacts:
    """Host verification boundary: caller attests facts; checksum binds exact slots.
    This is NOT an independent fact checker or a cryptographic signature.
    """

    done: tuple[str, ...]
    blocked: tuple[str, ...]
    source_id: str
    receipt_sha256: str
    verified: bool

    def validate(self) -> None:
        if (
            self.verified is not True
            or type(self.source_id) is not str
            or not re.fullmatch(r"[A-Za-z0-9._:-]{1,80}", self.source_id)
        ):
            raise ValueError("host verification and bounded source identity required")
        for slot in (self.done, self.blocked):
            if type(slot) is not tuple or not 1 <= len(slot) <= 8:
                raise ValueError("require one to eight verified facts per slot")
            if any(
                type(fact) is not str
                or not 1 <= len(fact) <= 200
                or fact != fact.strip()
                or any(unicodedata.category(c).startswith("C") or unicodedata.category(c) in ("Zl", "Zp") for c in fact)
                for fact in slot
            ):
                raise ValueError("invalid plain-text fact")
        if len(set(self.done + self.blocked)) != len(self.done + self.blocked):
            raise ValueError("duplicate or cross-slot conflicting fact")
        digest = hashlib.sha256(
            json.dumps(
                {"done": self.done, "blocked": self.blocked, "source_id": self.source_id},
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
            ).encode()
        ).hexdigest()
        if type(self.receipt_sha256) is not str or self.receipt_sha256 != digest:
            raise ValueError("receipt does not bind exact facts")


def render_report(state, facts: HostProgressFacts, *, scope: str, override_order: str | None = None):
    if type(facts) is not HostProgressFacts:
        raise TypeError("explicit HostProgressFacts required")
    facts.validate()
    if type(scope) is not str or scope not in SCOPES:
        raise ValueError("explicit supported scope required")
    if override_order is not None and (type(override_order) is not str or override_order not in HINTS):
        raise ValueError("invalid explicit current-turn override")
    state = restore(state)
    row = state["rules"].get(scope) or state["rules"].get("default")
    order = override_order or (row["order"] if row else "completed")
    origin = "current_override" if override_order else ("saved_preference" if row else "default_order")
    chosen = ("completed", "blocked") if order == "completed" else ("blocked", "completed")
    values = {"completed": facts.done, "blocked": facts.blocked}
    labels = {"completed": "已完成：", "blocked": "卡点："}
    return {
        "text": "\n".join(labels[key] + fact for key in chosen for fact in values[key]),
        "sections": [{"kind": key, "facts": list(values[key])} for key in chosen],
        "scope": scope,
        "order": order,
        "order_source": origin,
        "source_id": facts.source_id,
        "receipt_sha256": facts.receipt_sha256,
        "llm_calls": 0,
        "llm_tokens": {"in": 0, "out": 0},
        "preference_write": False,
    }
