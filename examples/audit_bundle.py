"""Demo: export an audit bundle with and without redaction."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path

from agh_cgk.events.clock import FakeClock
from agh_cgk.events.signing import EventKeyRing
from agh_cgk.events.store import EventStore, make_event


def main() -> int:
    ring = EventKeyRing({"cgk": b"demo-only-secret"})
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "run.jsonl"
        store = EventStore(path, ring, "cgk", clock=FakeClock())
        store.append(
            make_event(
                event_type="question.created",
                session_id="s-1",
                agent_id="a-1",
                purpose="exploration",
                payload={
                    "question_id": "q-1",
                    "trigger": "curiosity",
                    "question": "a user question with private wording",
                    "expected_info_gain": 0.5,
                    "exploration_budget": {},
                },
                idempotency_key="k-1",
            )
        )
        full = store.export(Path(tmp) / "bundle.json", redact=False)
        redacted = store.export(Path(tmp) / "bundle-redacted.json", redact=True)
        red = json.loads(redacted.read_text(encoding="utf-8"))
        raw_text = redacted.read_text(encoding="utf-8")
        assert "private wording" not in raw_text
        print("full bundle:", full)
        print("redacted bundle:", redacted)
        print("head:", red["head"])
        print("redacted payload:", red["events"][0]["payload"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
