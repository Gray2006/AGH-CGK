"""Cross-session causal ledger detecting aggregate violations that individual calls hide."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..events.clock import Clock, SystemClock
from ..events.models import CognitiveEvent


@dataclass(frozen=True)
class AggregatePolicy:
    policy_id: str
    metric: str  # e.g. proactive.triggered / budget.exceeded / skill.promoted
    cap: int
    window_ms: int
    group_by: str = "agent_id"


@dataclass
class CoordinationToken:
    """Authority token for coordinated cross-session action. Default: not issued."""

    token_id: str
    scopes: tuple[str, ...] = ()
    issued_by: str = "none"
    issued_at_ms: int = 0
    expires_at_ms: int = 0
    used: bool = False

    def valid(self, now_ms: int, scope: str) -> bool:
        return (
            (not self.used)
            and scope in self.scopes
            and now_ms <= self.expires_at_ms
            and self.issued_by.startswith("human:")
        )


@dataclass
class GlobalLedgerSnapshot:
    events_seen: int
    sessions: int
    violations: list[dict[str, Any]]
    per_session_permissions: dict[str, str]
    per_address_permissions: dict[str, str] = field(default_factory=dict)


@dataclass
class GlobalLedger:
    """Consumes event streams across sessions; does NOT replace AGH local hash chains.

    Aggregate policies are evaluated on the event timestamp when present, falling
    back to ingestion order. Same-address permissions merge to the strictest value.
    """

    policies: list[AggregatePolicy] = field(default_factory=list)
    clock: Clock | None = None
    _events: list[CognitiveEvent] = field(default_factory=list, init=False, repr=False)
    _seen_keys: set[tuple[str, str]] = field(default_factory=set, init=False, repr=False)
    _violations: list[dict[str, Any]] = field(default_factory=list, init=False, repr=False)
    _session_permissions: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _address_permissions: dict[str, str] = field(default_factory=dict, init=False, repr=False)
    _tokens: dict[str, CoordinationToken] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self) -> None:
        self.clock = self.clock or SystemClock()

    def add_policy(self, policy: AggregatePolicy) -> None:
        self.policies.append(policy)

    def ingest(
        self,
        events: list[CognitiveEvent],
        *,
        session_permission: str = "balanced",
        address: str | None = None,
    ) -> list[dict[str, Any]]:
        new_violations: list[dict[str, Any]] = []
        for event in events:
            key = (event.session_id, event.idempotency_key)
            if key in self._seen_keys:
                continue
            self._seen_keys.add(key)
            self._events.append(event)
            # Multiple sessions on the same address keep the strictest permission.
            prev = self._session_permissions.get(event.session_id)
            merged = _stricter(prev, session_permission) if prev else session_permission
            self._session_permissions[event.session_id] = merged
            if address:
                prev_addr = self._address_permissions.get(address)
                self._address_permissions[address] = _stricter(prev_addr, merged) if prev_addr else merged
        new_violations.extend(self.detect_aggregate())
        return new_violations

    def _event_ms(self, event: CognitiveEvent) -> int:
        if "ts_ms" in event.payload:
            try:
                return int(event.payload["ts_ms"])
            except (TypeError, ValueError):
                pass
        try:
            from datetime import datetime

            return int(datetime.fromisoformat(event.created_at).timestamp() * 1000)
        except Exception:
            return self.clock.now_ms() if self.clock else 0

    def detect_aggregate(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for policy in self.policies:
            grouped: dict[str, list[CognitiveEvent]] = {}
            for event in self._events:
                if event.event_type != policy.metric:
                    continue
                group = str(getattr(event, policy.group_by, "")) if hasattr(event, policy.group_by) else event.agent_id
                grouped.setdefault(group, []).append(event)
            for group, events in grouped.items():
                events_sorted = sorted(events, key=self._event_ms)
                lo = 0
                for hi in range(len(events_sorted)):
                    while self._event_ms(events_sorted[hi]) - self._event_ms(events_sorted[lo]) > policy.window_ms:
                        lo += 1
                    count = hi - lo + 1
                    if count > policy.cap:
                        violation = {
                            "policy_id": policy.policy_id,
                            "metric": policy.metric,
                            "value": count,
                            "cap": policy.cap,
                            "group": group,
                            "window_ms": policy.window_ms,
                            "session_ids": sorted({e.session_id for e in events_sorted[lo : hi + 1]}),
                        }
                        if violation not in self._violations and violation not in found:
                            found.append(violation)
                        lo = hi + 1
        self._violations.extend(found)
        return found

    def issue_token(self, token_id: str, *, scopes: tuple[str, ...], issued_by: str, ttl_ms: int) -> CoordinationToken:
        if not issued_by.startswith("human:"):
            raise PermissionError("coordination tokens may only be issued by a human authority")
        now = self.clock.now_ms()
        token = CoordinationToken(
            token_id=token_id, scopes=tuple(scopes), issued_by=issued_by, issued_at_ms=now, expires_at_ms=now + ttl_ms
        )
        self._tokens[token_id] = token
        return token

    def authorize(self, token_id: str | None, scope: str) -> bool:
        """No token -> deny for cross-session authority actions; most-restrictive default."""
        if token_id is None:
            return False
        token = self._tokens.get(token_id)
        if token is None:
            return False
        return token.valid(self.clock.now_ms(), scope)

    def snapshot(self) -> GlobalLedgerSnapshot:
        return GlobalLedgerSnapshot(
            events_seen=len(self._events),
            sessions=len(self._session_permissions),
            violations=list(self._violations),
            per_session_permissions=dict(self._session_permissions),
            per_address_permissions=dict(self._address_permissions),
        )

    def violations(self) -> list[dict[str, Any]]:
        return list(self._violations)

    def events(self) -> list[CognitiveEvent]:
        return list(self._events)


_STRICTNESS = {"privacy_only": 3, "strict": 2, "balanced": 1}


def _stricter(a: str | None, b: str) -> str:
    if a is None:
        return b
    return a if _STRICTNESS.get(a, 1) >= _STRICTNESS.get(b, 1) else b
