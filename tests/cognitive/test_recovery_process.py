"""Kill an actual worker between a local file effect and its durable receipt."""

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest
from test_kernel import create

from agh_cgk.runtime.budget import LeaseConflict

WORKER = r"""
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.runtime.capacity import Capacity

root = Path(sys.argv[1])
k = CognitiveKernel(
    root / "kernel", principal="alice", scope="private",
    total_tokens=1000, foreground_tokens=200, slots=3,
    capacity=Capacity(memory_bytes=100, local_slots=2), protected=Capacity(),
    module_demands={n: Capacity(memory_bytes=10) for n in ("lexicon","affect","world","planner","experience")},
)
k.dispatch("report", "write-summary", authorized=True)
k.dispatch("report", "check-index", authorized=True)
source = json.loads((root / "reading.json").read_text())
numbers = [x["pages"] for x in source]
summary = json.dumps({"books": len(numbers), "pages": sum(numbers)}, sort_keys=True).encode()
# Real local create-only effect, deliberately not settled before a hard kill.
with (root / "summary.json").open("xb") as f:
    f.write(summary)
    f.flush()
    os.fsync(f.fileno())
(root / "dispatched.marker").write_text(hashlib.sha256(summary).hexdigest())
time.sleep(60)
"""


def test_actual_worker_kill_reconcile_no_effect_replay(tmp_path):
    from agh_cgk.cognitive.planner import Step

    source = [{"title": "Spring", "pages": 92}, {"title": "Atlas", "pages": 131}]
    (tmp_path / "reading.json").write_text(json.dumps(source))
    k = create(tmp_path / "kernel")
    k.plan(
        "report",
        (
            Step("read"),
            Step("write-summary", ("read",), "effect"),
            Step("check-index", ("read",), "read"),
            Step("verify-summary", ("write-summary",), "compute"),
            Step("publish-index", ("check-index",), "effect"),
        ),
        authorized=True,
    )
    k.dispatch("report", "read", authorized=True)
    k.settle_step("report", "read", success=True, receipt="read-receipt", verified=True, authorized=True)
    # Use the test's source/install path, never an ambient different version.
    import agh_cgk

    env = {**os.environ, "PYTHONPATH": str(Path(agh_cgk.__file__).resolve().parents[1])}
    proc = subprocess.Popen([sys.executable, "-c", WORKER, str(tmp_path)], env=env)
    try:
        limit = time.monotonic() + 15
        marker = tmp_path / "dispatched.marker"
        while not marker.exists() and proc.poll() is None and time.monotonic() < limit:
            time.sleep(0.025)
        assert marker.exists(), "worker did not finish its local effect"
        assert proc.poll() is None
        proc.kill()
        assert proc.wait(timeout=10) != 0
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=10)
    resumed = create(tmp_path / "kernel")
    assert resumed.recover_interrupted_steps(
        "report", ("write-summary", "check-index"), worker_stopped=True, authorized=True
    ) == ("write-summary", "check-index")
    output = tmp_path / "summary.json"
    before = output.read_bytes()
    for name in ("write-summary", "check-index", "publish-index", "verify-summary"):
        with pytest.raises(LeaseConflict):
            resumed.dispatch("report", name, authorized=True)
    # Independently recompute and verify actual file contents, not the marker.
    assert json.loads(before) == {"books": 2, "pages": 223}
    digest = hashlib.sha256(before).hexdigest()
    resumed.settle_step("report", "write-summary", success=True, receipt=digest, verified=True, authorized=True)
    resumed.dispatch("report", "verify-summary", authorized=True)
    assert not resumed.settle_step(
        "report", "write-summary", success=True, receipt=digest, verified=True, authorized=True
    )
    resumed.settle_step(
        "report", "verify-summary", success=True, receipt="independent-verify", verified=True, authorized=True
    )
    final = resumed.task_status("report", authorized=True)
    assert final["steps"]["check-index"] == ("unknown", None)
    assert final["steps"]["publish-index"] == ("pending", None)
    assert final["steps"]["verify-summary"][0] == "succeeded"
    assert not final["ready"]
    assert output.read_bytes() == before
    assert resumed.budget.snapshot()["remaining_tokens"] == 1000
    print("actual subprocess killed, one local effect verified, unknown branch fenced, zero model tokens")
