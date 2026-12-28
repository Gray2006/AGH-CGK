"""Integration tests for the public, offline task surface."""

from pathlib import Path
from types import SimpleNamespace

from agh_cgk.composition import Contract, Pipeline, subgoals
from agh_cgk.experiments import Contrast, Design, shared_effects
from agh_cgk.exploration import Experiment
from agh_cgk.tasks import Fact, Task, TaskLedger


def test_task_api(tmp_path):
    db = TaskLedger(tmp_path / "v1.sqlite")
    assert all(
        callable(getattr(db, method))
        for method in (
            "record",
            "propose",
            "review",
            "compose",
            "propose_transfer",
            "plan",
            "monitor",
            "performance",
            "experiment",
            "policy",
            "record_costs",
            "probe_steps",
            "next_experiment",
            "explore",
            "boundaries",
            "remember",
            "recall",
            "forget",
        )
    )
    assert Pipeline(("filter",)).strategy.startswith("pipeline-v1:")
    assert Contract(frozenset(), frozenset(["out"])).provides == {"out"}
    assert subgoals(frozenset(["a"]), {}, frozenset()) == {"a"}
    assert Fact("a", "b", "c", "source", 0).at == 0
    assert Task("p", "g", "s").goal == "g"
    assert isinstance(db.explore("p", "g", "v", low=0, high=1), Experiment)
    grid = Design((("n", (0, 1)),))
    rows = db.experiment("p", "g", "v", "id", grid, lambda _: True)
    assert isinstance(rows[0], Contrast)
    assert not shared_effects({"one": rows})


def test_boardphase_adapter_offline(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[2] / "examples"))
    from boardphase_validation import run

    def parse(text):
        return SimpleNamespace(
            devices=[s for s in text.splitlines() if s.startswith("- U")],
            edges=[s for s in text.splitlines() if s.startswith("- E")],
        )

    for i in range(30):
        folder = tmp_path / str(i)
        folder.mkdir()
        (folder / "material.md").write_text(f"- U{i}\n- E{i}\n", encoding="utf-8")
    result = run(tmp_path, tmp_path / "board.sqlite", parse)
    assert result["review_passed"] == [0, 8]
    assert result["monitor_passed"] == 16
    assert set(result["steps"]) == {"left-align", "dash"}
