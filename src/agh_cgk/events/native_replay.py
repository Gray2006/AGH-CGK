"""Rebuild the memory portion of a signed log. Never persist a derived index."""

from .replay import apply_event, reduce_events


def restore(events, native):
    # Only memory events use these two tables. Retain event order for counts
    # and send identifiers and outcome tags only, without raw memory contents.
    state = reduce_events(())
    rows, payloads = [], []
    for event in events:
        kind = event.event_type
        if kind not in ("memory.written", "memory.retrieved"):
            apply_event(state, event)
            continue
        payload = event.payload
        mid = payload["memory_id"]
        if type(mid) is not str or len(rows) >= 1048576:
            raise ValueError("unsupported memory record")
        if kind == "memory.written":
            if not isinstance(payload["evidence_refs"], list) or not {"question_id", "content_hash"} <= payload.keys():
                raise ValueError("unsupported memory payload")
            code = 0
        else:
            code = 1 if payload["verified"] else 2
        rows.append((mid, code))
        payloads.append(payload)
        state["counts"][kind] = state["counts"].get(kind, 0) + 1
    versions, reads = native.memory_replay(rows)
    for pos, version in versions:
        payload = payloads[pos]
        state["memories"][rows[pos][0]] = {
            "question_id": payload["question_id"],
            "content_hash": payload["content_hash"],
            "evidence_refs": list(payload["evidence_refs"]),
            "version": version,
            "deleted": False,
        }
    for pos, ok, rejected in reads:
        state["memory_retrievals"][rows[pos][0]] = {"ok": ok, "rejected": rejected}
    return state, len(rows)
