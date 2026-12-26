"""Synthetic CPU-only skill cache microbenchmark; run with each version's PYTHONPATH."""

import statistics
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk import __version__
from agh_cgk.adapters.agh_adapter import sha256_hex
from agh_cgk.background import SkillStore
from agh_cgk.loop import CGKContext
from agh_cgk.skills.graph import Skill, SkillCandidate


def main():
    with TemporaryDirectory() as location:
        store = SkillStore(Path(location) / "benchmark.sqlite")
        ctx = CGKContext()
        for i in range(64):
            key = f"skill:bench-{i}"
            skill = Skill(key)
            artifact = "认知架构可以整合记忆、决策与学习。"
            for j in range(5):
                version = f"v{j}"
                skill.versions[version] = SkillCandidate(
                    key,
                    version,
                    f"v{j - 1}" if j else None,
                    "skill",
                    artifact,
                    sha256_hex({"artifact": artifact}),
                    "q-001",
                    artifact,
                    status="promoted",
                    verified_checks={"replay": True, "contract": True, "diversity": True},
                )
                skill.history.append(version)
            skill.active_version = "v4"
            ctx.skills._skills[key] = skill
        with store.transaction() as db:
            store._save(db, ctx)
        store.refresh(ctx)
        results = []
        for _ in range(5):
            t = time.perf_counter()
            for _ in range(200):
                store.refresh(ctx)
            results.append((time.perf_counter() - t) / 200 * 1000)
        print(__version__, "64 skills × 5 versions", "ms/refresh", results, "median", statistics.median(results))


if __name__ == "__main__":
    main()
