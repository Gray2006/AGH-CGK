"""Rebuild the memory and reasoning portions of a signed log. Never persist a derived index."""

from .replay import apply_event, reduce_events


def restore(events, native):
    # Tables are independent. Send only identifiers and event tags to Rust.
    state = reduce_events(())
    rows, payloads = [], []
    runs, checkpoints, flags = [], [], bytearray()
    counts = state["counts"]
    for event in events:
        kind = event.event_type
        if kind in ("reasoning.step", "reasoning.deferred"):
            payload = event.payload
            run_id = payload["run_id"]
            if type(run_id) is not str or len(runs) >= 1048576:
                raise ValueError("unsupported reasoning record")
            runs.append(run_id)
            flags.append(kind == "reasoning.deferred")
            checkpoints.append(payload)
            counts[kind] = counts.get(kind, 0) + 1
            continue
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
        counts[kind] = counts.get(kind, 0) + 1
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
    if runs:
        for first, steps, last, delay in native.reasoning_replay(runs, bytes(flags)):
            record = {
                "steps": steps,
                "deferred": delay is not None,
                "last_checkpoint": "" if last is None else checkpoints[last]["checkpoint_hash"],
            }
            if delay is not None:
                record.update(defer_reason=checkpoints[delay]["reason"], target_tier=checkpoints[delay]["target_tier"])
            state["reasoning"][runs[first]] = record
    return state, len(rows) + len(runs)
