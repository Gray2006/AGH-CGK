"""Bounded, opt-in sharing of host-verified immutable intermediate artifacts."""

from collections import OrderedDict
from dataclasses import dataclass
from threading import RLock

from .budget import _identifier, _integer


@dataclass(frozen=True)
class ArtifactKey:
    principal: str
    scope: str
    artifact: str
    module_version: str
    permission_revision: str
    evidence_revision: str

    def __post_init__(self):
        for value in vars(self).values():
            _identifier(value)


@dataclass(frozen=True)
class VerifiedArtifact:
    content: bytes
    receipt: str
    expires_at_ms: int

    def __post_init__(self):
        if type(self.content) is not bytes:
            raise ValueError("immutable bytes required")
        _identifier(self.receipt)
        _integer(self.expires_at_ms)


class ArtifactCache:
    """Neither authorization service nor verification oracle.

    Host supplies the *current* permission/evidence revisions and verified
    receipts. Exact-key equality is required; expiry is exclusive. The host
    must invalidate on withdrawal and use a new revision after changes.
    """

    def __init__(self, max_bytes: int, max_entries: int):
        _integer(max_bytes, positive=True)
        _integer(max_entries, positive=True)
        self.max_bytes, self.max_entries = max_bytes, max_entries
        self._data = OrderedDict()
        self._bytes = 0
        self._lock = RLock()

    def _remove(self, key):
        self._bytes -= len(self._data.pop(key).content)

    def put_verified(self, key: ArtifactKey, value: VerifiedArtifact, *, now_ms: int):
        _integer(now_ms)
        if type(key) is not ArtifactKey or type(value) is not VerifiedArtifact:
            raise ValueError("invalid artifact")
        if now_ms >= value.expires_at_ms or len(value.content) > self.max_bytes:
            return False
        with self._lock:
            if key in self._data:
                self._remove(key)
            while self._data and (
                len(self._data) >= self.max_entries or self._bytes + len(value.content) > self.max_bytes
            ):
                self._remove(next(iter(self._data)))
            self._data[key] = value
            self._bytes += len(value.content)
            return True

    def get(self, key: ArtifactKey, *, now_ms: int):
        _integer(now_ms)
        if type(key) is not ArtifactKey:
            raise ValueError("invalid key")
        with self._lock:
            value = self._data.get(key)
            if value is None:
                return None
            if now_ms >= value.expires_at_ms:
                self._remove(key)
                return None
            self._data.move_to_end(key)
            return value

    def invalidate_scope(self, principal: str, scope: str):
        _identifier(principal)
        _identifier(scope)
        with self._lock:
            keys = [k for k in self._data if (k.principal, k.scope) == (principal, scope)]
            for key in keys:
                self._remove(key)
            return len(keys)
