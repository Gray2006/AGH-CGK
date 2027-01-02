"""Versioned lazy module lifecycle with host-local capacity reservations."""

from collections.abc import Callable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from threading import RLock
from types import MappingProxyType
from uuid import uuid4

from .budget import LeaseConflict, _identifier
from .capacity import Capacity, CapacityPool


@dataclass(frozen=True, order=True)
class ModuleKey:
    name: str
    version: str

    def __post_init__(self):
        _identifier(self.name)
        _identifier(self.version)


@dataclass(frozen=True)
class ModuleSpec:
    key: ModuleKey
    requires: tuple[ModuleKey, ...]
    demand: Capacity
    factory: Callable[[Mapping], object]
    dispose: Callable[[object], None]

    def __post_init__(self):
        if (
            type(self.key) is not ModuleKey
            or type(self.requires) is not tuple
            or any(type(k) is not ModuleKey for k in self.requires)
            or len(set(self.requires)) != len(self.requires)
            or type(self.demand) is not Capacity
            or not callable(self.factory)
            or not callable(self.dispose)
        ):
            raise ValueError("invalid module specification")


@dataclass
class _Loaded:
    value: object
    lease_id: str
    references: int = 0
    quarantined: bool = False


class ModuleRegistry:
    """A single trusted scope; do not share mutable instances across principals.

    Registrations are immutable per key/version. A parent holds its
    dependencies until successful eviction. Host factories must clean up
    partial allocations if construction fails. Failed disposal quarantines
    the instance and retains capacity until the host reconciles it.
    """

    def __init__(self, pool: CapacityPool):
        self._capacity = pool
        self._specs: dict[ModuleKey, ModuleSpec] = {}
        self._loaded: dict[ModuleKey, _Loaded] = {}
        self._loading: set[ModuleKey] = set()
        self._lock = RLock()

    def register(self, spec: ModuleSpec):
        if type(spec) is not ModuleSpec:
            raise ValueError("invalid specification")
        with self._lock:
            if spec.key in self._specs:
                raise LeaseConflict("module version already registered")
            self._specs[spec.key] = spec

    def _load(self, key, background):
        if key in self._loading:
            raise LeaseConflict("module dependency cycle")
        if key in self._loaded:
            loaded = self._loaded[key]
            if loaded.quarantined:
                raise LeaseConflict("module quarantined")
            return loaded
        if key not in self._specs:
            raise LeaseConflict("unknown module version")
        spec = self._specs[key]
        self._loading.add(key)
        held = []
        lease_id = uuid4().hex
        acquired = False
        try:
            for dep in spec.requires:
                entry = self._load(dep, background)
                entry.references += 1
                held.append(dep)
            self._capacity.acquire(lease_id, spec.demand, background=background)
            acquired = True
            value = spec.factory(MappingProxyType({d: self._loaded[d].value for d in held}))
            loaded = _Loaded(value, lease_id)
            self._loaded[key] = loaded
            return loaded
        except BaseException:
            # Dependency instances remain idle in the cache for reuse/eviction.
            # The registered factory contract owns any failed partial allocation.
            if acquired:
                self._capacity.release(lease_id)
            for dep in held:
                self._loaded[dep].references -= 1
            raise
        finally:
            self._loading.remove(key)

    @contextmanager
    def use(self, key: ModuleKey, *, background=False):
        if type(key) is not ModuleKey or type(background) is not bool:
            raise ValueError("invalid module request")
        with self._lock:
            loaded = self._load(key, background)
            loaded.references += 1
        try:
            yield loaded.value
        finally:
            with self._lock:
                loaded.references -= 1

    @contextmanager
    def use_bundle(self, keys, *, background=False):
        """All-or-nothing local preparation for an explicitly selected route.

        A failed bundle removes only newly loaded idle dependencies. Existing
        cached modules and active users stay intact. Factories must obey the
        local module contract, and failed disposal remains quarantined.
        """
        if (
            type(keys) is not tuple
            or any(type(k) is not ModuleKey for k in keys)
            or len(set(keys)) != len(keys)
            or type(background) is not bool
        ):
            raise ValueError("invalid module bundle")
        with self._lock:
            before = set(self._loaded)
            held = []
            try:
                for key in keys:
                    entry = self._load(key, background)
                    entry.references += 1
                    held.append(key)
            except BaseException:
                for key in held:
                    self._loaded[key].references -= 1
                # Evict outside-in; parent disposal releases dependency refs.
                while True:
                    removed = False
                    for key in tuple(self._loaded):
                        if key not in before:
                            try:
                                removed = self.evict(key) or removed
                            except Exception as exc:
                                raise LeaseConflict("bundle disposal requires host reconciliation") from exc
                    if not removed:
                        break
                raise
            values = MappingProxyType({key: self._loaded[key].value for key in held})
        try:
            yield values
        finally:
            with self._lock:
                for key in held:
                    self._loaded[key].references -= 1

    def evict(self, key: ModuleKey) -> bool:
        """No disposal of active modules; failed disposal remains quarantined."""
        with self._lock:
            loaded = self._loaded.get(key)
            if loaded is None or loaded.references or loaded.quarantined:
                return False
            spec = self._specs[key]
            loaded.quarantined = True
            try:
                spec.dispose(loaded.value)
            except BaseException:
                # Closing may have partially succeeded; do not reuse or reclaim.
                raise
            self._capacity.release(loaded.lease_id)
            del self._loaded[key]
            for dep in spec.requires:
                self._loaded[dep].references -= 1
            return True

    def evict_idle(self):
        removed = []
        with self._lock:
            while True:
                was = len(removed)
                for key in tuple(self._loaded):
                    if self.evict(key):
                        removed.append(key)
                if len(removed) == was:
                    return tuple(removed)

    def status(self):
        with self._lock:
            return tuple((key, row.references, row.quarantined) for key, row in sorted(self._loaded.items()))
