"""Optional read index over verified events. Signed log remains authoritative."""

from copy import deepcopy
from threading import RLock

from ..adapters.agh_adapter import LogTampered
from .store import EventStore


class IndexedEventStore(EventStore):
    def __init__(self, *args, **kwargs):
        self._lock = RLock()
        self._uncertain = False
        self._writing = False
        super().__init__(*args, **kwargs)
        self.verify()
        self._reindex()
        self.native_replayed = 0
        if self.indexed and self._events:
            self._restore_state()

    def _restore_state(self):
        import cgk_metrics

        from .native_replay import restore
        from .replay import state_digest

        try:
            state, count = restore(self._events, cgk_metrics)
            if not count:
                return
            last = next(e for e in reversed(self._log.entries) if e.type == "cognitive.event")
            if state_digest(state) != last.payload.get("state_digest"):
                return
        except (AttributeError, ValueError, KeyError, TypeError, IndexError, RuntimeError, OverflowError):
            return
        self._state = state
        self.native_replayed = count

    def _reindex(self):
        self._index = None
        try:
            import cgk_metrics

            if cgk_metrics.API_VERSION != 1:
                return
            index = cgk_metrics.EventIndex()
            for i, event in enumerate(self._events):
                index.append(event.event_type, i)
            self._index = index
        except (ImportError, AttributeError, OSError, TypeError, ValueError, RuntimeError):
            return

    @property
    def indexed(self):
        return self._index is not None

    def _check(self):
        if self._uncertain:
            raise RuntimeError("uncertain log write, reopen and verify the signed log")

    def append(self, event, *, allow_duplicate=False):
        with self._lock:
            self._check()
            before = len(self._events)
            log_size = len(self._log.entries)
            if self._writing:
                raise RuntimeError("nested event write")
            index = self._index
            if index is not None:
                try:
                    index.prepare(event.event_type, before)
                except (AttributeError, ValueError, TypeError, RuntimeError, OverflowError):
                    self._index = index = None
            self._writing = True
            try:
                signed = super().append(event, allow_duplicate=allow_duplicate)
            except BaseException as exc:
                self._state = None
                if index is not None:
                    index.abort()
                if isinstance(exc, (OSError, LogTampered)) or len(self._log.entries) != log_size:
                    self._uncertain = True
                raise
            finally:
                self._writing = False
            if index is not None:
                try:
                    if len(self._events) == before:
                        # Duplicate or degraded event, no new cognitive row.
                        index.abort()
                    elif len(self._events) == before + 1 and signed.event_type == event.event_type:
                        index.commit(before)
                    else:
                        self._index = None
                except (AttributeError, ValueError, TypeError, RuntimeError, OverflowError):
                    # The signed write already succeeded. Never retry it here.
                    self._index = None
            return signed

    def rotate_file(self, new_path):
        with self._lock:
            self._check()
            if self._writing:
                raise RuntimeError("rotation during event write")
            old_path = self.path
            try:
                result = super().rotate_file(new_path)
            except BaseException:
                self.path = old_path
                raise
            self._reindex()
            self.native_replayed = 0
            return result

    def verify(self):
        with self._lock:
            self._check()
            return super().verify()

    def rotate_signing_key(self, kid):
        with self._lock:
            self._check()
            return super().rotate_signing_key(kid)

    def export(self, out, *, redact=False):
        with self._lock:
            self._check()
            return super().export(out, redact=redact)

    def replay(self):
        with self._lock:
            self._check()
            return deepcopy(super().replay())

    def count(self, event_type):
        with self._lock:
            self._check()
            if self._index is None or type(event_type) is not str:
                return super().count(event_type)
            return self._index.count(event_type)

    def matching(self, event_type):
        with self._lock:
            self._check()
            if self._index is None or type(event_type) is not str:
                return tuple(e for e in self._events if e.event_type == event_type)
            return tuple(self._events[i] for i in self._index.positions(event_type))
