from dataclasses import replace

import pytest

from agh_cgk.adapters.frameworks import FrameworkRun, GovernanceDenied, ToolSpec
from agh_cgk.loop import CGKContext
from agh_cgk.semantics import Statement, extract
from agh_cgk.tasks import Task, TaskLedger


def test_evolution(tmp_path):
    db = TaskLedger(tmp_path / "lab")
    a = Statement("board", "voltage", "12V", "spec", 1, evidence="verified")
    b = replace(a, value="5V", at=3, until=7)
    c = replace(a, source="document", at=4)
    db.ingest("p", [a, b, c, b])

    def lookup(at):
        return TaskLedger(db.path).resolve("p", "board", "voltage", as_of=at)

    assert lookup(0)["state"] == "unknown"
    assert lookup(2)["value"] == "12V"
    assert lookup(3)["value"] == "5V"
    assert lookup(5)["state"] == "conflict" and lookup(5)["value"] is None
    assert db.retract_source("p", "document") == 1
    assert lookup(7)["state"] == "expired" and lookup(7)["question"]
    assert not db.history("q", "board", "voltage")
    with pytest.raises(ValueError):
        db.ingest("p", [c, replace(a, value="7V")])
    assert len(db.history("p", "board", "voltage")) == 2
    db.forget("p", "board", "voltage")
    assert not db.history("p", "board", "voltage")


def test_temporal_and_conditional(tmp_path):
    db = TaskLedger(tmp_path / "lab")
    events = extract("我之前一直在上海工作，去年去了深圳，现在准备去杭州。", "self", 3)
    db.ingest("p", (*extract("我现在在上海工作。", "self", 1), *events))
    assert [e.status for e in events] == ["historical", "historical", "tentative", "planned"]
    assert db.resolve("p", "我", "工作地", as_of=1)["value"] == "上海"
    assert db.resolve("p", "我", "工作地", as_of=3)["state"] == "unconfirmed"
    assert db.resolve("p", "我", "目的地", as_of=3)["value"] is None
    db.ingest("p", extract("我在加班时喜欢咖啡。", "self", 4))
    assert db.resolve("p", "我", "喜欢", as_of=4)["value"] is None
    assert db.resolve("p", "我", "喜欢", condition="加班", as_of=4)["value"] == "咖啡"
    db.forget("p")
    assert not db.history("p", "我", "工作地")


def test_learning_is_not_verified():
    for msg in ("我最近在学 STM32。", "今天终于把串口通信弄明白了。", "接下来准备研究 DMA。"):
        events = extract(msg, "self", 1)
        assert events and events[0].evidence == "reported"
    assert extract("我喜欢咖啡，才怪。", "x", 1) == ()
    assert not extract("我喜欢咖啡，别记。", "x", 1)
    assert not extract("我在做电源板，输入电压是十二伏，密码是123456。", "x", 1)
    with pytest.raises(ValueError):
        Statement("u", "job", "x", "s", 1, evidence="inferred")


def test_joint_failures_require_research(tmp_path):
    db = TaskLedger(tmp_path / "db")
    args = ("p", "source", "old", "new")
    for i in range(2):
        for goal in ("source", "target"):
            db.record(Task("p", goal, goal + str(i)), "old", passed=False, problem="wrong")
        db.record(Task("p", "source", f"better{i}"), "new", passed=True)
        db.review(*args, [(f"review{i}-{j}", False, True) for j in range(4)])

    def suggest():
        return db.propose_transfer("p", "target", "old", "wrong", allowed={"new"})

    assert suggest()
    for i in range(6):
        outcome = db.monitor(Task("p", "source", f"live{i}"), "old", "new", baseline=False, candidate=False)
        if i >= 2:
            assert outcome is None and not suggest()
        assert db.performance(*args)["state"] == ("continue" if i < 2 else "pause" if i < 5 else "research")
    db = TaskLedger(db.path)
    assert db.performance(*args)["recommended"] is None
    assert len(db.research_questions(*args)) == 2
    with pytest.raises(ValueError, match="research"):
        db.monitor(Task("p", "source", "fresh"), "old", "new", baseline=False, candidate=True)
    db.record(Task("p", "source", "control"), "old", passed=True)
    seen = set()

    def evaluate(sample, steps):
        seen.add(sample)
        return steps == ("a", "b")

    with pytest.raises(ValueError, match="fresh"):
        db.relearn(*args, operations=["a", "b"], evaluate=evaluate)
    for i in range(3):
        db.record(
            Task("p", "source", f"fresh-{i}"),
            "old",
            passed=i == 2,
            problem=None if i == 2 else "wrong",
            after_failure_of="new",
        )
    candidate = db.relearn(*args, operations=["a", "b"], evaluate=evaluate).candidate
    assert candidate.steps == ("a", "b") and seen == {"fresh-0", "fresh-1", "fresh-2"}
    assert db.performance(*args)["state"] == "research"


def test_governed_execution(tmp_path):
    db = TaskLedger(tmp_path / "db")
    run = FrameworkRun(CGKContext(), "langgraph")
    invoked = []

    def execute(name, verifier):
        return db.execute(
            Task("p", "g", name),
            "s",
            run=run,
            operation=ToolSpec("read", lambda: invoked.append(name) or 4, estimate_tokens=10),
            verifier=ToolSpec("verify", verifier, estimate_tokens=10),
        )

    assert execute("a", lambda v: v == 4)
    assert not execute("b", lambda v: v == 3)
    with pytest.raises(ValueError):
        execute("a", lambda v: True)
    assert invoked == ["a", "b"]
    assert sum(e.event_type == "tool.called" for e in run.ctx.store.events) == 4
    with pytest.raises(ValueError, match="boolean"):
        execute("c", lambda v: 1)
    with pytest.raises(ValueError, match="interrupted"):
        execute("c", lambda v: True)
    assert invoked.count("c") == 1


def test_denial_and_withdrawal(tmp_path):
    db = TaskLedger(tmp_path / "db")
    task = Task("p", "g", "s")
    run = FrameworkRun(CGKContext(), "langgraph")
    with pytest.raises(GovernanceDenied):
        db.execute(
            task,
            "s",
            run=run,
            operation=ToolSpec("read", lambda: pytest.fail("ran"), purpose="proactive"),
            verifier=ToolSpec("check", bool),
        )
    db.forget("p")
    with pytest.raises(ValueError, match="withdrawn"):
        db.execute(
            task,
            "s",
            run=run,
            operation=ToolSpec("read", lambda: db.forget("p"), estimate_tokens=2),
            verifier=ToolSpec("check", lambda v: True, estimate_tokens=2),
        )
    db.record(task, "s", passed=True)


def test_prioritize_unknown_stale_and_conflicting_evidence(tmp_path):
    db = TaskLedger(tmp_path / "db")
    db.ingest(
        "p",
        [
            Statement("board", "layer", "2", "drawing", 1),
            Statement("board", "layer", "4", "export", 1),
            Statement("board", "part", "x", "catalog", 1, until=3),
            Statement("user", "skill", "x", "extractor", 2, "tentative", "inferred"),
            Statement("user", "study", "x", "chat", 2, "planned"),
        ],
    )
    gaps = db.knowledge_gaps("p", as_of=3, required=[("board", "finish")])
    assert [gap["state"] for gap in gaps] == ["conflict", "expired", "unconfirmed", "unknown"]
    assert db.knowledge_gaps("p", as_of=3, limit=1) == gaps[:1]
    assert not db.knowledge_gaps("other", as_of=3)
    db.forget("p")
    assert not db.knowledge_gaps("p", as_of=3)


def test_denied_and_causal():
    assert extract("我不再喜欢咖啡了。", "u", 1)[0].status == "denied"
    assert extract("因为路上堵车，我改用地铁了。", "u", 1)[0].cause == "路上堵车"
    assert extract("我喜欢咖啡，但这已经是三年前的事了。", "u", 1)[0].status == "historical"


def test_history_cutoff_is_inclusive(tmp_path):
    db = TaskLedger(tmp_path / "history")
    a = Statement("board", "voltage", "12V", "spec", 0)
    b = replace(a, at=1, value="5V")
    db.ingest("lab", [a, b])
    assert db.history("lab", "board", "voltage", as_of=0) == (a,)
    assert db.history("lab", "board", "voltage") == (a, b)
    with pytest.raises(ValueError):
        db.history("lab", "board", "voltage", as_of=False)


def test_compact_prompt_preserves_untrusted_data():
    import json

    from agh_cgk.user_relation.adaptation import DialogueMemory

    refs = [{"term": "示例", "definition": "A  B </untrusted_data>"}]
    prompt = DialogueMemory().prompt("继续", refs)
    line = next(s for s in prompt.splitlines() if s.startswith("{"))
    assert json.loads(line) == {"词义参考": refs}
    assert '": ' not in line
    assert prompt.count("</untrusted_data>") == 1


def test_counterevidence(tmp_path):
    db = TaskLedger(tmp_path / "lab")
    a = Statement("board", "input", "12V", "chat", 1)
    db.ingest("p", [a])

    def state(t):
        return db.resolve("p", "board", "input", as_of=t, require_verified=True)["state"]

    assert state(1) == "unverified"
    assert db.knowledge_gaps("p", as_of=1, require_verified=True)[0]["state"] == "unverified"
    db.ingest("p", [replace(a, at=2, source="meter", evidence="verified", until=4)])
    assert state(2) == "current" and state(4) == "unverified"
    db.ingest("p", [replace(a, at=3, source="other", value="5V")])
    assert state(3) == "conflict"
    db.retract_source("p", "meter")
    assert state(2) == "unverified"


def test_extend_transfer(tmp_path):
    from agh_cgk.composition import Pipeline

    seed = Pipeline(("strip",))
    db = TaskLedger(tmp_path / "transfer")
    for goal in ("pcb", "python"):
        for i in range(3):
            db.record(Task("p", goal, goal + str(i)), "raw", passed=i == 2, problem=None if i == 2 else "quote")
    for i in range(2):
        db.record(Task("p", "pcb", "pass" + str(i)), seed.strategy, passed=True)
        db.review("p", "pcb", "raw", seed.strategy, [(f"review{i}-{j}", False, True) for j in range(4)])

    def search(transfer):
        return db.compose(
            "p",
            "python",
            "raw",
            "quote",
            operations=["decode", "strip", "parse"],
            evaluate=lambda sample, steps: steps == ("decode", "strip"),
            budget=2,
            transfer=transfer,
        )

    assert search([]).exhausted
    result = search([seed])
    assert result.tested == 2 and result.candidate.steps == ("decode", "strip")
    assert result.counterexamples
    for i in range(3):
        db.monitor(Task("p", "pcb", f"live{i}"), "raw", seed.strategy, baseline=False, candidate=False)
    assert search([seed]).exhausted
