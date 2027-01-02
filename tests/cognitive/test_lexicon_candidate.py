from dataclasses import replace

import pytest
from test_kernel import create

from agh_cgk.cognitive.lexicon import Sense


def test_repeated_distinct_direct_observations_candidate_never_active(tmp_path):
    k = create(tmp_path / "kernel")
    base = Sense("o1", "private", "alice", "云桥", "sense", "先备份", ("工作",), "s1", 1, 1, False, "user_observation")

    def propose():
        return k.propose_word(
            "云桥", ("工作",), effective_ms=400, known_ms=400, minimum_sources=3, minimum_span_ms=100, authorized=True
        )

    k.record_word(base, authorized=True)
    # Replaying the same source and observing imported/assistant quotes do not count.
    k.record_word(replace(base, event_id="o2", effective_ms=50, recorded_ms=50), authorized=True)
    k.record_word(replace(base, event_id="q", source="q", origin="assistant_quote"), authorized=True)
    k.record_word(replace(base, event_id="i", source="i", origin="imported_example"), authorized=True)
    assert propose()["state"] == "insufficient"
    k.record_word(replace(base, event_id="o3", source="s2", effective_ms=120, recorded_ms=120), authorized=True)
    k.record_word(replace(base, event_id="o4", source="s3", effective_ms=190, recorded_ms=190), authorized=True)
    # A purely observed candidate does not become a known personal meaning.
    candidate = propose()
    assert candidate["state"] == "candidate" and candidate["sources"] == ("s1", "s2", "s3")
    assert candidate["meaning"] == "先备份" and not candidate["confirmed"] and candidate["requires_confirmation"]
    assert k.word("云桥", ("工作",), effective_ms=400, known_ms=400, authorized=True).meaning is None
    k.withdraw_word_source("s3", authorized=True)
    assert propose()["state"] == "insufficient"
    k.record_word(replace(base, event_id="o5", source="s4", effective_ms=200, recorded_ms=200), authorized=True)
    assert propose()["state"] == "candidate"
    k.record_word(
        replace(base, event_id="o6", source="different", meaning="核对", effective_ms=201, recorded_ms=201),
        authorized=True,
    )
    assert propose()["state"] == "conflict"
    k.record_word(
        replace(base, event_id="confirmed", source="owner-confirmed", confirmed=True, origin="user_confirmation"),
        authorized=True,
    )
    assert propose()["state"] == "already_confirmed"
    assert k.word("云桥", ("工作",), effective_ms=400, known_ms=400, authorized=True).meaning == "先备份"
    with pytest.raises(PermissionError):
        k.propose_word("云桥", ("工作",), effective_ms=400, known_ms=400, authorized=False)
