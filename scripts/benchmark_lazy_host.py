"""Paired cold-process import and real local operation; Linux RSS only."""

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

from agh_cgk.cognitive.affect_memory import AffectObservation, AffectTransition
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.lexicon import Sense
from agh_cgk.runtime.capacity import Capacity

CHILD = """
import importlib,json,resource,sys
from pathlib import Path
route,arm,path=sys.argv[1:4]
if route=="kernel":
    from agh_cgk.cognitive.kernel import CognitiveKernel
    from agh_cgk.cognitive.lexicon import Sense
    from agh_cgk.runtime.capacity import Capacity
    k=CognitiveKernel(Path(path),principal="alice",scope="private",total_tokens=1000,foreground_tokens=200,
      slots=2,capacity=Capacity(memory_bytes=100),protected=Capacity(),module_demands={n:Capacity(memory_bytes=10)
      for n in ("lexicon","affect","world","planner","experience","training")})
    k.record_word(Sense("one","private","alice","词","m","含义",("c",),"s",1,1,True),authorized=True)
    a=k.word("词",("c",),effective_ms=2,known_ms=2,authorized=True)
    result={"meaning":a.meaning,"state":a.state,"calls":a.model_calls}
elif route=="word":
    module=importlib.import_module("agh_cgk.adapters.dsh_next_bridge" if arm=="old" else "agh_cgk.cognitive.host_word")
    result=module.lookup({"protocol":module.PROTOCOL,"term":"词","contexts":["c"]},Path(path),
      principal="alice",scope="private",allowed_terms=("词",),owner_consent=True,now_ms=2)
else:
    module=importlib.import_module(
        "agh_cgk.adapters.dsh_next_context" if arm=="old" else "agh_cgk.cognitive.host_context")
    result=module.lookup({"protocol":module.PROTOCOL,"context":"work","episode":"task","source_kind":"direct-user",
      "mode":"reply","hidden_context_needed":True},Path(path),principal="alice",scope="private",
      allowed_episodes=(("work","task"),),owner_consent=True,now_ms=2,max_age_ms=10)
import agh_cgk
print(json.dumps({"result":result,"agh_loaded":"agh" in sys.modules,
  "rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"package_origin":agh_cgk.__file__},ensure_ascii=False))
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--old", type=Path, required=True)
    parser.add_argument("--new", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    root = args.output.resolve()
    root.mkdir(parents=True, exist_ok=True)
    if (root / "report.json").exists():
        raise RuntimeError("preserve first benchmark")
    fixed = root / "fixture.sqlite"
    k = CognitiveKernel(
        fixed,
        principal="alice",
        scope="private",
        total_tokens=1000,
        foreground_tokens=200,
        slots=2,
        capacity=Capacity(memory_bytes=100),
        protected=Capacity(),
        module_demands={n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience")},
    )
    k.record_word(Sense("one", "private", "alice", "词", "m", "含义", ("c",), "s", 1, 1, True), authorized=True)
    k.record_affect_transition(
        AffectTransition(
            AffectObservation("a", "private", "alice", "person", "s", 1, 1, (("concern", 5000),), "listen", True),
            "work",
            "task",
        ),
        authorized=True,
    )
    rows = []
    for route in ("kernel", "word", "context"):
        for i in range(15):
            pair = {}
            for arm in ("old", "new") if i % 2 == 0 else ("new", "old"):
                package = (args.old if arm == "old" else args.new).resolve()
                data = (root / f"kernel-{arm}-{i}.sqlite") if route == "kernel" else fixed
                env = {**os.environ, "PYTHONPATH": str(package)}
                start = time.perf_counter_ns()
                p = subprocess.run(
                    [sys.executable, "-c", CHILD, route, arm, str(data)],
                    cwd=root,
                    env=env,
                    capture_output=True,
                    text=True,
                    check=True,
                    timeout=30,
                )
                record = json.loads(p.stdout)
                assert Path(record["package_origin"]).resolve().is_relative_to(package)
                record["wall_ms"] = (time.perf_counter_ns() - start) / 1e6
                pair[arm] = record
            assert pair["old"]["result"] == pair["new"]["result"]
            assert pair["old"]["agh_loaded"] and not pair["new"]["agh_loaded"]
            rows.append({"route": route, "pair": i, **pair})
    summary = []
    for route in ("kernel", "word", "context"):
        selected = [r for r in rows if r["route"] == route]
        report = {"route": route, "pairs": len(selected), "exact": True}
        for arm in ("old", "new"):
            times = sorted(r[arm]["wall_ms"] for r in selected)
            report[arm] = {
                "median_ms": statistics.median(times),
                "max_ms": times[-1],
                "median_rss_kib": statistics.median(r[arm]["rss_kib"] for r in selected),
            }
        summary.append(report)
    (root / "report.json").write_text(
        json.dumps(
            {"summary": summary, "rows": rows, "linux_rss_kib": True, "cold_processes": True, "model_calls": 0},
            ensure_ascii=False,
            indent=2,
        )
    )
    print(summary)


if __name__ == "__main__":
    main()
