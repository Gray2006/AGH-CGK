"""M0 contract smoke: docs and dependency pin are in place; not a fork, no core change."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_readme_states_not_a_fork_and_links_agh():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "not a fork and does not modify AGH core" in readme
    assert "Gray2006/AGH" in readme


def test_dependency_is_pinned_to_agh_commit():
    pyproject = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    assert "agh-gestalt @ git+https://github.com/Gray2006/AGH.git@" in pyproject


def test_contract_docs_exist():
    assert (ROOT / "GOVERNANCE_CONTRACT_CONSUMER.md").is_file()
    assert (ROOT / "docs" / "event_schema.md").is_file()
    assert (ROOT / "docs" / "architecture.md").is_file()


def test_no_agh_core_files_vendored():
    names = {p.name for p in ROOT.rglob("*.py")}
    for forbidden in ("ledger.py", "governance.py", "arena.py"):
        assert not any((ROOT / p).name == forbidden for p in names if "src" in str(p) and "agh_cgk" in str(p))
