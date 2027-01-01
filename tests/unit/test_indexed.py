from concurrent.futures import ThreadPoolExecutor

import pytest
from agh_cgk.events.indexed import IndexedEventStore
from agh_cgk.events.signing import EventKeyRing
from agh_cgk.events.store import EventStore, make_event


def event(i):
    return make_event(event_type="question.created", session_id="s", agent_id="a",
                      purpose="exploration", idempotency_key=str(i),
                      payload=dict(question_id=str(i), question="q", trigger="curiosity",
                                   expected_info_gain=0.5, exploration_budget={}))


def test_durable_index(tmp_path):
    path = tmp_path / "events"
    ring = EventKeyRing({"k": b"test"})
    store = IndexedEventStore(path, ring, "k")
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(store.append, [event(i % 10) for i in range(40)]))
    assert store.count("question.created") == 10
    assert store.matching("question.created") == store.events
    assert store.matching("unknown") == ()
    original = EventStore(path, ring, "k")
    assert original.replay() == store.replay() == IndexedEventStore(path, ring, "k").replay()
    assert not store.check_recorded_digests()
    store.rotate_file(tmp_path / "next")
    assert store.count("question.created") == 0


def test_write_failure(tmp_path, monkeypatch):
    ring = EventKeyRing({"k": b"test"})
    path = tmp_path / "events"
    store = IndexedEventStore(path, ring, "k")
    store.append(event(1))
    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(store._log, "append", fail)
    with pytest.raises(OSError):
        store.append(event(2))
    with pytest.raises(RuntimeError):
        store.replay()
    reopened = IndexedEventStore(path, ring, "k")
    assert reopened.count("question.created") == 1
    reopened.append(event(2))
    assert not reopened.check_recorded_digests()


def test_native_contract():
    native = pytest.importorskip("cgk_metrics")
    index = native.EventIndex()
    with pytest.raises(ValueError):
        index.append("a", 1)
    assert index.count("a") == 0
    index.append("甲", 0)
    assert index.positions("甲") == [0]
    assert IndexedEventStore(None, EventKeyRing({"k": b"test"}), "k").indexed


def test_ambiguous_ack_recover_once(tmp_path, monkeypatch):
    ring = EventKeyRing({"k": b"test"})
    path = tmp_path / "events"
    store = IndexedEventStore(path, ring, "k")
    append = store._log.append
    item = event(2)

    def lost_ack(*args):
        append(*args)
        raise RuntimeError("lost acknowledgement")

    monkeypatch.setattr(store._log, "append", lost_ack)
    with pytest.raises(RuntimeError):
        store.append(item)
    with pytest.raises(RuntimeError):
        store.append(item)
    recovered = IndexedEventStore(path, ring, "k")
    recovered.append(item)
    assert recovered.count(item.event_type) == 1
    assert recovered.replay() == EventStore(path, ring, "k").replay()


def test_index_rejects_corrupt_prefix(tmp_path):
    import json
    from agh_cgk.adapters.agh_adapter import LogTampered

    ring = EventKeyRing({"k": b"test"})
    path = tmp_path / "events"
    store = IndexedEventStore(path, ring, "k")
    store.append(event(3))
    row = json.loads(path.read_text())
    row["seq"] += 1
    path.write_text(json.dumps(row))
    with pytest.raises(LogTampered):
        IndexedEventStore(path, ring, "k")
