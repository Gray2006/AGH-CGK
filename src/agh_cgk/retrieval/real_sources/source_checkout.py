"""Explicit, staged Git-source updates. Never switch the active installation."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import tomllib
from pathlib import Path

from agh_cgk import __version__
from agh_cgk.retrieval.real_sources.release_metadata import ROOT, _installed_version, _version, official_latest

OFFICIAL_GIT = ROOT + ".git"


def _git(cwd: Path, *args: str, timeout: int = 120) -> str:
    # No inherited Git overrides, credentials, hooks, global URL rewrites or local repo code execution.
    allowed = {
        "PATH",
        "Path",
        "SYSTEMROOT",
        "SystemRoot",
        "WINDIR",
        "HOME",
        "USERPROFILE",
        "TMP",
        "TEMP",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "HTTPS_PROXY",
        "HTTP_PROXY",
        "NO_PROXY",
        "https_proxy",
        "http_proxy",
        "no_proxy",
        "SSL_CERT_FILE",
        "SSL_CERT_DIR",
    }
    env = {k: v for k, v in os.environ.items() if k in allowed}
    env.update(
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_TERMINAL_PROMPT="0",
        GIT_NO_REPLACE_OBJECTS="1",
        GIT_OPTIONAL_LOCKS="0",
    )
    result = subprocess.run(
        [
            "git",
            "-c",
            "credential.helper=",
            "-c",
            f"core.hooksPath={os.devnull}",
            "-c",
            "fetch.recurseSubmodules=false",
            *args,
        ],
        cwd=cwd,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=timeout,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(f"Git {args[0]} failed; original source remains unchanged")
    return result.stdout.decode("utf-8", errors="strict").strip()


def _stage(source: Path, destination: Path, version: str, remote: str) -> dict:
    """Use a separate local object copy and fetch only the approved tag; private test seam for a Git fixture."""
    version = ".".join(map(str, _version(version)))
    source = source.resolve(strict=True)
    if not source.is_dir() or Path(_git(source, "rev-parse", "--show-toplevel")).resolve() != source:
        raise ValueError("source must be the root of an existing Git checkout")
    if not destination.is_absolute() or destination.parent.resolve(strict=True) != destination.parent:
        raise ValueError("destination must have a real absolute parent directory")
    if destination == source or source in destination.parents or destination.exists() or destination.is_symlink():
        raise ValueError("destination must be a new directory outside the source checkout")
    old_head = _git(source, "rev-parse", "HEAD")
    destination.mkdir(mode=0o700, exist_ok=False)
    try:
        # The local clone copies only existing Git objects, not uncommitted files.
        _git(
            destination.parent,
            "clone",
            "--local",
            "--no-hardlinks",
            "--no-tags",
            "--no-checkout",
            str(source),
            str(destination),
        )
        ref = f"refs/cgk-update/v{version}"
        _git(
            destination,
            "fetch",
            "--no-tags",
            "--no-recurse-submodules",
            "--no-write-fetch-head",
            remote,
            f"refs/tags/v{version}:{ref}",
        )
        commit = _git(destination, "rev-parse", "--verify", f"{ref}^{{commit}}")
        # No hooks or external filters are installed in the new clone; only checkout the tagged files.
        _git(destination, "checkout", "--detach", commit)
        project = tomllib.loads((destination / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        if project.get("name") != "agh-cgk" or project.get("version") != version:
            raise ValueError("official tag/package identity mismatch")
        _git(destination, "remote", "set-url", "origin", remote)
        if _git(source, "rev-parse", "HEAD") != old_head:
            raise RuntimeError("source changed concurrently; do not activate staged output")
        return {
            "status": "prepared",
            "version": version,
            "commit": commit,
            "source_head": old_head,
            "destination": str(destination),
            "installed": False,
            "original_changed": False,
            "network_transfer": "git_missing_objects_for_tag",
        }
    except BaseException:
        shutil.rmtree(destination)
        raise


def prepare_source_update(
    source: Path, destination: Path, *, approved_version: str, installed: str = __version__
) -> dict:
    """Explicit user action only; check official formal release before fetching the approved tag."""
    target = official_latest()
    if _version(target["version"]) != _version(approved_version) or _installed_version(
        target["version"]
    ) <= _installed_version(installed):
        raise ValueError("approved version is not a newer current formal release")
    if _git(source.resolve(strict=True), "config", "--local", "--get", "remote.origin.url") not in {ROOT, OFFICIAL_GIT}:
        raise ValueError("source origin is not the official CGK repository")
    return _stage(source, destination, target["version"], OFFICIAL_GIT)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Prepare a verified CGK source update without installing it")
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--destination", required=True, type=Path)
    parser.add_argument("--approved-version", required=True)
    args = parser.parse_args(argv)
    try:
        out = prepare_source_update(args.source, args.destination, approved_version=args.approved_version)
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
        parser.exit(2, "Update not prepared. Check official version, Git checkout and separate destination.\n")
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
