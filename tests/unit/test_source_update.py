import subprocess

import pytest

from agh_cgk.adapters.source_update import _stage


def git(cwd, *args):
    return subprocess.check_output(["git", *args], cwd=cwd, stderr=subprocess.DEVNULL, text=True).strip()


@pytest.fixture
def repositories(tmp_path):
    remote = tmp_path / "remote"
    remote.mkdir()
    git(remote, "init")
    git(remote, "config", "user.name", "Fixture")
    git(remote, "config", "user.email", "fixture@example.invalid")
    manifest = remote / "pyproject.toml"
    manifest.write_text('[project]\nname="agh-cgk"\nversion="1.3.0"\n')
    git(remote, "add", ".")
    git(remote, "commit", "-m", "old")
    git(remote, "tag", "v1.3.0")
    source = tmp_path / "old"
    git(tmp_path, "clone", str(remote), str(source))
    manifest.write_text('[project]\nname="agh-cgk"\nversion="1.4.0"\n')
    (remote / "new-feature.txt").write_text("new feature only")
    git(remote, "add", ".")
    git(remote, "commit", "-m", "new")
    git(remote, "tag", "v1.4.0")
    (source / "private-not-committed.txt").write_text("do not copy")
    return source, remote


def test_prepare_real_git_delta_keeps_original(repositories, tmp_path):
    source, remote = repositories
    old = git(source, "rev-parse", "HEAD")
    destination = tmp_path / "staged"
    r = _stage(source, destination, "1.4.0", str(remote))
    assert r["status"] == "prepared" and r["installed"] is False
    assert r["commit"] == git(remote, "rev-parse", "v1.4.0")
    assert git(source, "rev-parse", "HEAD") == old
    assert (source / "private-not-committed.txt").read_text() == "do not copy"
    assert not (destination / "private-not-committed.txt").exists()
    assert (destination / "new-feature.txt").read_text() == "new feature only"


def test_no_overwrite_and_failed_fetch_cleans_only_new_directory(repositories, tmp_path):
    source, remote = repositories
    existing = tmp_path / "existing"
    existing.mkdir()
    (existing / "marker").write_text("keep")
    with pytest.raises(ValueError):
        _stage(source, existing, "1.4.0", str(remote))
    assert (existing / "marker").read_text() == "keep"
    missing = tmp_path / "missing"
    with pytest.raises(RuntimeError):
        _stage(source, missing, "9.9.9", str(remote))
    assert not missing.exists()


def test_preview_can_stage_only_approved_formal_upgrade(repositories, tmp_path, monkeypatch):
    from agh_cgk.retrieval.real_sources import source_checkout

    source, remote = repositories
    # Use local Git fixture for actual staging; official metadata/network
    # boundary is frozen explicitly, not a real external request.
    git(source, "config", "remote.origin.url", source_checkout.OFFICIAL_GIT)
    monkeypatch.setattr(source_checkout, "official_latest", lambda: {"version": "1.4.0", "url": "fixture"})
    monkeypatch.setattr(source_checkout, "_stage", lambda a, b, c, _r: _stage(a, b, c, str(remote)))
    with pytest.raises(ValueError):
        source_checkout.prepare_source_update(source, tmp_path / "bad", approved_version="1.4.0a2", installed="1.4.0a1")
    result = source_checkout.prepare_source_update(
        source, tmp_path / "formal", approved_version="1.4.0", installed="1.4.0a1"
    )
    assert result["status"] == "prepared" and not result["installed"]
    assert (source / "private-not-committed.txt").read_text() == "do not copy"
