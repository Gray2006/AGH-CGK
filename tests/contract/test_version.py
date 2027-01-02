"""Version contract: pyproject, package, changelog and docs stay in sync."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _pyproject_version() -> str:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    match = re.search(r'^version\s*=\s*"([^"]+)"', text, re.M)
    assert match, "pyproject version missing"
    return match.group(1)


def _package_version() -> str:
    from agh_cgk import __version__

    return __version__


def _changelog_versions() -> list[str]:
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    return re.findall(r"^## (\d+\.\d+\.\d+(?:(?:a|b|rc)\d+)?)(?=\s|$)", text, re.M)


def test_pyproject_and_package_versions_match():
    assert _pyproject_version() == _package_version()


def test_changelog_latest_entry_matches_version():
    versions = _changelog_versions()
    assert versions, "changelog has no version headings"
    assert versions[0] == _package_version()


def test_changelog_has_no_duplicate_versions():
    versions = _changelog_versions()
    assert len(versions) == len(set(versions))


def test_versioning_and_references_docs_exist():
    assert (ROOT / "docs" / "versioning.md").is_file()
    assert (ROOT / "docs" / "references.md").is_file()
    versioning = (ROOT / "docs" / "versioning.md").read_text(encoding="utf-8")
    assert _package_version() in versioning
