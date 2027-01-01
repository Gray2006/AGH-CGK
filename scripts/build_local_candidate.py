"""Build an explicit, unpublished CGK wheel for the tested AGH 5.16.0 resolver."""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

LEGACY = "agh-gestalt @ git+https://github.com/Gray2006/AGH.git@36ec0da031c5819fe207cd9bfa8265a99c68868d"
CANDIDATE = "agh-gestalt==5.16.0"


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    destination = args.output.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix="cgk-candidate-") as tmp:
        work = Path(tmp) / "source"
        shutil.copytree(
            root,
            work,
            ignore=shutil.ignore_patterns(
                ".git",
                ".venv",
                "venv",
                "build",
                "dist",
                "*.egg-info",
                "target",
                "__pycache__",
                ".pytest_cache",
                ".ruff_cache",
            ),
        )
        metadata = work / "pyproject.toml"
        original = metadata.read_text(encoding="utf-8")
        if original.count(LEGACY) != 1:
            raise ValueError("unexpected legacy pin; refusing automatic replacement")
        metadata.write_text(original.replace(LEGACY, CANDIDATE), encoding="utf-8")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "wheel",
                "--no-deps",
                "--no-build-isolation",
                "--wheel-dir",
                str(destination),
                ".",
            ],
            cwd=work,
            check=True,
        )


if __name__ == "__main__":
    main()
