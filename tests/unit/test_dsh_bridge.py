import hashlib
import json
import os
import sqlite3
import subprocess
import sys

import pytest

from agh_cgk.adapters.dsh_bridge import PROTOCOL, dispatch


def req(op, **kwargs):
    return {"protocol": PROTOCOL, "op": op, **kwargs}


def test_disabled_and_actual_stateless_review(tmp_path):
    path = tmp_path / "disabled"
    status = dispatch(req("status"), path)
    assert status["backend"] == "actual-python-cgk" and status["status"] == "disabled"
    assert not path.exists()
    r = dispatch(req("review", user="构建为什么失败？", draft="需要注意的是，解析失败。希望这能帮到你！"), path)
    assert r["text"] == "解析失败。" and r["audit_verified"] and not r["state_written"]
    assert r["model_calls"] == 0 and not path.exists()
    with pytest.raises(ValueError, match="consent"):
        dispatch(req("observe", user="以后回答简短。", draft="好。", event_id="a" * 64), path)


def test_real_cgk_state_observation_and_subprocess_restart(tmp_path):
    path = tmp_path / "profile"
    request = req("observe", user="以后回答请尽量简短。", draft="好的。", event_id="a" * 64)
    first = dispatch(request, path, consent=True)
    assert first["observed_turns"] == 1 and "一两句" in first["guidance"]
    assert first["audit_verified"] and first["state_written"]
    second = dispatch(request, path, consent=True)
    assert second["duplicate"] and not second["state_written"] and second["observed_turns"] == 1
    p = subprocess.run(
        [sys.executable, "-m", "agh_cgk.adapters.dsh_bridge", "--state-dir", str(path), "--consent"],
        input=json.dumps(req("status")),
        encoding="utf-8",
        env={**os.environ, "PYTHONIOENCODING": "ascii"},
        capture_output=True,
        check=True,
    )
    resumed = json.loads(p.stdout)
    assert resumed["observed_turns"] == 1 and resumed["guidance"] == first["guidance"]
    with pytest.raises(ValueError, match="identity"):
        dispatch({**request, "draft": "different"}, path, consent=True)
    isolation = dispatch(req("status"), tmp_path / "separate", consent=True)
    assert isolation["observed_turns"] == 0 and isolation["guidance"] == ""
    with sqlite3.connect(path / "cgk-dsh.sqlite") as db:
        raw, sha = db.execute("select raw,sha from state").fetchone()
        assert hashlib.sha256(raw).hexdigest() == sha
        assert "history" not in json.loads(raw)["dialogue"]
        db.execute("update state set raw=?", (b"{}",))
    with pytest.raises(ValueError, match="integrity"):
        dispatch(req("status"), path, consent=True)


def test_no_unrecognized_operation_or_payload(tmp_path):
    with pytest.raises(ValueError):
        dispatch(req("execute", command="anything"), tmp_path)
    with pytest.raises(ValueError):
        dispatch(req("status", state_dir="elsewhere"), tmp_path)
    with pytest.raises(ValueError):
        dispatch(req("review", user="x" * 2001, draft="test"), tmp_path)
