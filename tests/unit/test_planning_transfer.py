"""Research forecasts, explicit voice choices and target-validated analogies."""

import pytest
from test_cognitive_kernel import context, make, sources
from test_long_term_continuity import chat

from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, AutonomyPolicy, ResearchTopic
from agh_cgk.reasoning import SymbolicRule, compare_interventions, review_transfer
from agh_cgk.user_relation.adaptation import Preferences
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy


def test_plan_is_read_only_and_matches_execution(tmp_path):
    topics = (
        ResearchTopic("goal", "goal", priority=1, requires=("middle",)),
        ResearchTopic("middle", "middle", priority=0.1, requires=("base",)),
        ResearchTopic("base", "base", priority=1),
        ResearchTopic("other", "other", priority=0),
    )
    ctx = context()
    k = make(tmp_path, topics=topics, provider=MockRetriever(sources("base") + sources("middle") + sources("goal")))
    before = k.store.snapshot()
    plan = k.research_plan(ctx)
    assert plan["gaps"]["goal"]["missing"] == ["base", "middle"]
    best = plan["choices"][0]
    assert best["steps"] == ["base", "middle", "goal"]
    assert best["if_deferred"] == "other"
    assert best["if_promoted"] == ["middle"]
    assert k.store.snapshot() == before and not k.research_audits()
    acted = k.tick(ctx)
    assert all(acted[field] == best[field] for field in ("topic", "goal", "steps", "question", "score"))
    assert acted["unlocked_topics"] == best["if_promoted"]
    assert k.tick(ctx)["topic"] == "middle"
    assert k.tick(ctx)["topic"] == "goal"
    assert k.research_plan(ctx)["remaining"] == 0
    ctx.clock.advance(DAY)
    recheck = next(p for p in k.research_plan(ctx)["choices"] if p["topic"] == "base")
    assert recheck["if_invalidated"] == ["goal", "middle"]


def test_suspension_never_consumes_research_quota(tmp_path):
    k = make(tmp_path)
    ctx = context()
    assert k.tick(ctx)["status"] == "promoted"
    with k.skill_store.edit() as loop:
        loop.ctx.skills.get("skill:queue").pending_recheck = True
    ctx.clock.advance(DAY)
    plan = k.research_plan(ctx)
    assert plan["gaps"]["queue"]["state"] == "suspended" and not plan["choices"]
    assert k.tick(ctx)["status"] == "idle_or_cap"
    assert k.store.snapshot()["research_times"] == []
    assert len(k.research_audits()) == 1


def test_forecast_privacy_pause_and_failure_cooldown(tmp_path):
    ctx = context()
    k = make(
        tmp_path,
        provider=MockRetriever(sources("queue")[:1]),
        policy=AutonomyPolicy(enabled=True, require_source_diversity=True),
    )
    k.tick(ctx)
    plan = k.research_plan(ctx)
    assert plan["gaps"]["queue"]["evidence"] == "single_origin"
    assert plan["gaps"]["queue"]["wait_ms"] == 2 * DAY and not plan["choices"]
    k.pause()
    assert k.research_plan(ctx) == {"status": "paused_or_clock_reversed"}
    ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    assert k.research_plan(ctx) == {"status": "disabled_or_private"}


def test_deliberate_cadence_wins_over_implicit_signals(tmp_path):
    rel = chat()
    rel.converse(user_message="以后请用完整句，语气正式一点。", reply_text="好的。")
    for _ in range(5):
        rel.converse(user_message="哈哈，好呀。", reply_text="好。")
    path = str(tmp_path / "profile.json")
    rel.persist_state(path)
    new = chat()
    new.load_state(path)
    for query, expected, banned in (
        ("这次用短句，用口语。", ("短句", "口语"), ("完整句", "书面表达")),
        ("聊聊音乐吧。", ("完整句", "书面表达"), ("短句", "口语")),
    ):
        new.converse(user_message=query, learn_unknown=False)
        system = new.ctx.llm.calls[-1]["system"]
        assert all(word in system for word in expected)
        assert all(word not in system for word in banned)
    new.converse(user_message="以后恢复默认表达风格。", reply_text="好。")
    p = new.dialogue.prefs
    assert p.preferred_register == p.preferred_rhythm == "auto"
    assert p.rhythm == p.register == 0


@pytest.mark.parametrize("text", ["他说“以后用短句”。", "我以后用短句写文章。", "以后不要用短句。", "这次用短句。"])
def test_voice_does_not_adopt_unintended_requests(text):
    p = Preferences()
    p.observe(text)
    assert p.preferred_rhythm == "auto"


RULES = (
    SymbolicRule("ready", ("edited", "approved"), "printable"),
    SymbolicRule("send", ("printable", "scheduled"), "published"),
)
MAP = {
    "edited": "built",
    "approved": "tested",
    "printable": "deployable",
    "scheduled": "window",
    "published": "deployed",
}
CASES = [({"built", "tested", "window"}, True), ({"built", "window"}, False), ({"built", "tested"}, False)]


def test_transfer_and_loss_of_support():
    result = review_transfer(RULES, MAP, "deployed", CASES)
    assert len(result.rules) == 2
    facts = {"built", "tested", "window"}
    assert compare_interventions(result.rules, facts, {"tested": False})["lost"] == ["deployable", "deployed"]
    assert compare_interventions(result.rules, facts, {"window": False})["retained"] == ["deployable"]
    assert compare_interventions(result.rules, {"built", "tested"}, {"window": True})["gained"] == ["deployed"]
    assert facts == CASES[0][0]
    with pytest.raises(ValueError):
        compare_interventions(result.rules, facts, {"deployed": True})


def test_failed_target_or_unused_rule_withholds_transfer():
    result = review_transfer(RULES, MAP, "deployed", [*CASES, ({"tested", "window"}, True)])
    assert result.failed_cases == (3,) and not result.rules
    extra = SymbolicRule("unused", ("edited",), "proof")
    result = review_transfer((*RULES, extra), {**MAP, "proof": "log"}, "deployed", CASES)
    assert not result.rules and result.untested_rules == ("unused",)


@pytest.mark.parametrize(
    ("mapping", "cases"),
    [
        (MAP, CASES[:1]),
        (MAP, [*CASES, ({"deployable", "window"}, True)]),
        ({**MAP, "edited": "tested"}, CASES),
        ({}, CASES),
    ],
)
def test_invalid_transfer_inputs(mapping, cases):
    with pytest.raises(ValueError):
        review_transfer(RULES, mapping, "deployed", cases)


def test_suspended_descendant_is_not_a_learning_gain(tmp_path):
    ctx = context()
    child = ResearchTopic("child", "child")
    k = make(tmp_path, topics=(child,), provider=MockRetriever(sources("child")))
    assert k.tick(ctx)["status"] == "promoted"
    with k.skill_store.edit() as loop:
        loop.ctx.skills.get("skill:child").pending_recheck = True
    topics = (ResearchTopic("base", "base"), ResearchTopic("child", "child", requires=("base",)))
    k = make(tmp_path, topics=topics, provider=MockRetriever(sources("base")))
    plan = k.research_plan(ctx)["choices"][0]
    assert plan["goal"] == "base" and not plan["if_promoted"]
    result = k.tick(ctx)
    assert result["status"] == "promoted"
    assert result["unlocked"] == result["unlocks"] == 0


def test_alternative_support_survives_intervention():
    rules = (SymbolicRule("first", ("train",), "arrive"), SymbolicRule("second", ("bus",), "arrive"))
    assert compare_interventions(rules, {"train", "bus"}, {"train": False}) == {
        "gained": [],
        "lost": [],
        "retained": ["arrive"],
    }
