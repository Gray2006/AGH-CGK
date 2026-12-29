import json
import sqlite3
import sys
from pathlib import Path

import pytest

from agh_cgk import update


def payload(tag="v1.3.0", **changes):
    return {
        "tag_name": tag,
        "html_url": f"{update.REPO}/releases/tag/{tag}",
        "draft": False,
        "prerelease": False,
        "body": "notes\x1b[31m",
        **changes,
    }


@pytest.mark.parametrize(
    ("tag", "current", "expected"),
    [
        ("v1.10.0", "1.9.9", "available"),
        ("v1.2.0", "1.2.0", "current"),
        ("v1.2.0", "2.0.0", "ahead"),
        ("v2.0.0", "1.99.99", "available"),
    ],
)
def test_version_order(monkeypatch, tag, current, expected):
    monkeypatch.setattr(update, "_fetch_release", lambda: payload(tag))
    result = update.check_for_updates(current=current)
    assert result.status == expected
    assert "\x1b" not in result.notes


@pytest.mark.parametrize("tag", ["v1.02.0", "v1.2.0-rc1", "main", "v1.2.0; echo bad", "v9999999.2.0"])
def test_bad_tags(monkeypatch, tag):
    monkeypatch.setattr(update, "_fetch_release", lambda: payload(tag))
    with pytest.raises(update.UpdateError):
        update.check_for_updates(current="1.2.0")


@pytest.mark.parametrize("changes", [{"draft": True}, {"prerelease": True}])
def test_unreleased(monkeypatch, changes):
    monkeypatch.setattr(update, "_fetch_release", lambda: payload(**changes))
    with pytest.raises(update.UpdateError):
        update.check_for_updates(current="1.2.0")


def test_foreign_url(monkeypatch):
    item = payload()
    item["html_url"] = "https://example.com/v1.3.0"
    monkeypatch.setattr(update, "_fetch_release", lambda: item)
    with pytest.raises(update.UpdateError):
        update.check_for_updates(current="1.2.0")


def mock_stage(monkeypatch, fail=None):
    monkeypatch.setattr(
        update,
        "check_for_updates",
        lambda: update.ReleaseCheck("1.2.0", "v1.3.0", "available", update.REPO, ""),
    )
    commands = []

    def run(args, cwd, timeout=180):
        commands.append(args)
        if fail is not None and fail(args):
            raise update.UpdateError("stage failure")
        if args[:2] == ["git", "clone"]:
            Path(args[-1]).mkdir()
        if args[:2] == ["git", "rev-parse"]:
            return "a" * 40
        if "from importlib.metadata" in " ".join(args):
            return "1.3.0"
        if args[-1] == "examples/adaptive_chat.py":
            return "签名验证 True"
        return ""

    monkeypatch.setattr(update, "_run", run)
    return commands


def test_stage_copies_state_and_db(tmp_path, monkeypatch):
    commands = mock_stage(monkeypatch)
    state = tmp_path / "old.json"
    state.write_text('{"sample":true}', encoding="utf-8")
    db = tmp_path / "old.sqlite"
    with sqlite3.connect(db) as connection:
        connection.execute("PRAGMA journal_mode=WAL")
        connection.execute("CREATE TABLE records (entry TEXT)")
        connection.execute("INSERT INTO records VALUES ('old')")
    target = tmp_path / "next"
    result = update.stage_update("v1.3.0", target, state=state, database=db)
    assert result["status"] == "ready"
    assert result["commit"] == "a" * 40
    assert (target / "private-state/dialogue.json").read_bytes() == state.read_bytes()
    with sqlite3.connect(target / "private-state/skills.sqlite") as connection:
        assert connection.execute("SELECT entry FROM records").fetchall() == [("old",)]
    assert json.loads((target / "update-receipt.json").read_text(encoding="utf-8")) == result
    assert commands[0][0:2] == ["git", "clone"]
    assert state.read_text(encoding="utf-8") == '{"sample":true}'


def test_refuse_existing_and_wrong_tag(tmp_path, monkeypatch):
    commands = mock_stage(monkeypatch)
    exists = tmp_path / "exists"
    exists.mkdir()
    with pytest.raises(update.UpdateError):
        update.stage_update("v1.3.0", exists)
    with pytest.raises(update.UpdateError):
        update.stage_update("v1.4.0", tmp_path / "never")
    assert not commands
    assert not (tmp_path / "never").exists()


def test_stage_failure_previous_untouched(tmp_path, monkeypatch):
    mock_stage(monkeypatch, fail=lambda args: "pip" in args)
    state = tmp_path / "old.json"
    state.write_text("unchanged", encoding="utf-8")
    target = tmp_path / "failed"
    with pytest.raises(update.UpdateError):
        update.stage_update("v1.3.0", target, state=state)
    assert state.read_text(encoding="utf-8") == "unchanged"
    assert json.loads((target / "update-receipt.json").read_text(encoding="utf-8"))["status"] == "failed"


def test_invalid_state_refused(tmp_path, monkeypatch):
    mock_stage(monkeypatch)
    with pytest.raises(update.UpdateError):
        update.stage_update("v1.3.0", tmp_path / "next", state=tmp_path / "absent")


def test_run_omits_model_credentials(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "fake")
    monkeypatch.setenv("CGK_REAL_LLM", "1")
    output = update._run(
        [sys.executable, "-c", "import os;print(os.getenv('OPENAI_API_KEY'),os.getenv('CGK_REAL_LLM'))"], tmp_path
    )
    assert output == "None 0"


def test_transport_rejects_redirect_and_huge_or_invalid_body(monkeypatch):
    from agh_cgk.retrieval.real_sources import release_metadata as adapter

    with pytest.raises(adapter.ReleaseFetchError):
        adapter._NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.com")

    class Response:
        def __init__(self, data):
            self.data = data

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            pass

        def read(self, limit):
            assert limit == adapter.MAX_RESPONSE + 1
            return self.data[:limit]

    class Opener:
        def __init__(self, data):
            self.data = data

        def open(self, request, timeout):
            assert request.full_url == adapter.LATEST
            assert timeout == 5
            assert request.get_header("Authorization") is None
            return Response(self.data)

    for data in (b"[]", b"invalid", b"x" * (adapter.MAX_RESPONSE + 1)):
        monkeypatch.setattr(adapter.urllib.request, "build_opener", lambda *_, data=data: Opener(data))
        with pytest.raises(update.UpdateError):
            update.check_for_updates(current="1.2.0")
