from pathlib import Path
from types import SimpleNamespace


def test_governed_import(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from domain_transfer import run

    for n in range(12):
        directory = tmp_path / str(n)
        directory.mkdir()
        (directory / "material.md").write_text(f"- U{n}\n- A{n}\n", encoding="utf-8")

    def parse(text):
        lines = [line for line in text.splitlines() if line.startswith("- ")]
        return SimpleNamespace(devices=lines[:1], edges=lines[1:])

    result = run(tmp_path, tmp_path, parse)
    for domain in ("board", "python", "research"):
        assert result[domain]["candidate"] == 8
        assert result[domain]["states"] == ["pending", "eligible"]
    assert result["calls"] == 112
