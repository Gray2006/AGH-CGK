"""Personal cadence, research value and reversible strategy comparisons."""

from test_cognitive_kernel import context, make, sources
from test_long_term_continuity import chat

from agh_cgk.adapters.retrieval import MockRetriever
from agh_cgk.cognition import DAY, AutonomyPolicy, ResearchTopic
from agh_cgk.user_relation.adaptation import Preferences


def test_rhythm_and_explicit_humor_across_restart(tmp_path):
    rel = chat()
    for text in ["今天不错，出门了。", "走了走，吹吹风。", "有点饿，吃点饭。", "以后可以偶尔开玩笑。"]:
        rel.converse(user_message=text, reply_text="好的。")
    path = str(tmp_path / "state.json")
    rel.persist_state(path)
    restored = chat("我也想听听。")
    restored.load_state(path)
    restored.converse(user_message="聊聊周末吧", learn_unknown=False)
    system = restored.ctx.llm.calls[-1]["system"]
    assert "用短句" in system and "偶尔幽默" in system
    restored.converse(user_message="这次别开玩笑，认真聊聊。", learn_unknown=False)
    assert "偶尔幽默" not in restored.ctx.llm.calls[-1]["system"]
    prefs = restored.dialogue.prefs
    assert "偶尔幽默" not in prefs.guidance("listen.space", style="normal", preferred_style="natural")
    prefs.observe("他说“以后别开玩笑”。")
    prefs.observe("这次别开玩笑。")
    assert prefs.humor == "light"
    prefs.observe("以后别开玩笑。")
    assert "不要开玩笑" in prefs.guidance("talk.answer", style="normal")


def test_rhythm_threshold_and_bounds():
    p = Preferences()
    for _ in range(2):
        p.observe("好的，明白。")
    assert "用短句" not in p.guidance("talk.answer", style="normal")
    for _ in range(10):
        p.observe("我喜欢在春暖花开的时候一个人去海边散步，也会在微风中坐下来看一本有趣的小说。")
    assert p.rhythm == -4 and p.valid()
    assert "完整句" in p.guidance("talk.answer", style="normal")
    assert "完整句" not in p.guidance("talk.answer", style="short")
    assert not Preferences(rhythm=True).valid()
    assert not Preferences(humor="arbitrary").valid()


def test_prioritize_last_missing_prerequisite(tmp_path):
    topics = (
        ResearchTopic("base", "base"),
        ResearchTopic("zoo", "zoo"),
        ResearchTopic("next", "next", requires=("base",)),
    )
    k = make(tmp_path, topics=topics, provider=MockRetriever(sources("base")))
    result = k.tick(context())
    assert result["topic"] == "base" and result["unlocks"] == 1
    assert result["status"] == "promoted"


def test_research_adapts_to_missing_diversity_after_restart(tmp_path):
    ctx = context()
    policy = AutonomyPolicy(enabled=True, require_source_diversity=True)
    first = make(tmp_path, provider=MockRetriever(sources("queue")[:1]), policy=policy).tick(ctx)
    assert first["research_quality"]["verdict"] == "single_origin"
    ctx.clock.advance(2 * DAY)
    second = make(tmp_path, policy=policy).tick(ctx)
    assert "distinct sources" in second["question"] and second["status"] == "promoted"
    ctx.clock.advance(DAY)
    assert "still support" in make(tmp_path, policy=policy).tick(ctx)["question"]


def test_rollback_overrides_rotation_and_expires_on_feedback_undo(tmp_path):
    rel = chat(longitudinal_feedback=True)
    good, bad = "anxiety.space", "anxiety.uncertainty"
    for i in range(8):
        key = bad if i % 2 == 0 else good
        rid = str(i)
        rel.dialogue.moves[rid] = "listen.detail"
        rel.dialogue.expression_moves[rid] = key
        rel.dialogue.outcomes.record(rid, "anxiety", set(), repaired=False, strategy=key, model_calls=1)
        rel.feedback(rid, "liked" if key == good else "disliked")
        if i < 7:
            assert not rel.expression_evaluation()["strategy_rollbacks"]
    path = str(tmp_path / "state.json")
    rel.persist_state(path)
    restored = chat("你在担心的是面试结果。", longitudinal_feedback=True)
    restored.load_state(path)
    assert restored.expression_evaluation()["strategy_rollbacks"] == {bad: good}
    out = restored.converse(user_message="我很担心面试结果。", learn_unknown=False)
    assert out["expression_plan"]["approach"] == "space"
    assert rel.rollback_learning()
    assert not rel.expression_evaluation()["strategy_rollbacks"]


def test_measured_unlocks_require_committed_success(tmp_path):
    topics = (ResearchTopic("base", "base"), ResearchTopic("child", "child", requires=("base",)))
    policy = AutonomyPolicy(enabled=True, require_source_diversity=True)
    ctx = context()
    k = make(tmp_path, topics=topics, policy=policy, provider=MockRetriever(sources("base")[:1]))
    failed = k.tick(ctx)
    assert failed["unlocks"] == 1 and failed["unlocked"] == 0
    assert k.tick(ctx)["status"] == "idle_or_cap"
    ctx.clock.advance(2 * DAY)
    k = make(tmp_path, topics=topics, policy=policy, provider=MockRetriever(sources("base")))
    promoted = k.tick(ctx)
    assert promoted["status"] == "promoted" and promoted["unlocked"] == 1
    assert k.research_evaluation() == {
        "attempts": 2,
        "promoted": 1,
        "unchanged": 0,
        "projected_unlocks": 2,
        "unlocked": 1,
    }


def test_recheck_does_not_double_count_unlocks(tmp_path):
    ctx = context()
    k = make(tmp_path)
    assert k.tick(ctx)["unlocked"] == 0
    ctx.clock.advance(DAY)
    assert k.tick(ctx)["status"] == "unchanged"
    assert k.research_evaluation() == {
        "attempts": 2,
        "promoted": 1,
        "unchanged": 1,
        "projected_unlocks": 0,
        "unlocked": 0,
    }


def test_strategy_trend_uses_delivery_order_and_clean_votes_only(tmp_path):
    rel = chat(longitudinal_feedback=True)
    key = "anxiety.space"
    memory = rel.dialogue
    for i in range(11):
        rid = str(i)
        memory.moves[rid] = "help.next" if i == 8 else "listen.space"
        memory.expression_moves[rid] = key
        memory.outcomes.record(
            rid, "anxiety", {"fallback"} if i == 9 else set(), repaired=False, strategy=key, model_calls=int(i != 10)
        )
    for i in reversed(range(1, 11)):
        rel.feedback(str(i), "liked" if i < 4 or i >= 8 else "disliked")
    assert rel.expression_evaluation()["strategy_trends"] == {}
    rel.feedback("0", "liked")
    path = str(tmp_path / "profile.json")
    rel.persist_state(path)
    restored = chat(longitudinal_feedback=True)
    restored.load_state(path)
    summary = restored.expression_evaluation()
    assert summary["strategy_trends"][key] == {"prior_positive": 4, "recent_positive": 0, "trend": "declining"}
    assert not summary["strategy_rollbacks"]
    restored.longitudinal_feedback = False
    assert "strategy_trends" not in restored.expression_evaluation()


def test_strategy_recovery_replaces_old_decline():
    rel = chat(longitudinal_feedback=True)
    memory = rel.dialogue
    key = "hurt.space"
    for i in range(12):
        rid = str(i)
        memory.moves[rid] = "listen.space"
        memory.expression_moves[rid] = key
        memory.outcomes.record(rid, "hurt", set(), repaired=False, strategy=key, model_calls=1)
        rel.feedback(rid, "corrected" if 4 <= i < 8 else "accepted")
        if i in (7, 9, 11):
            assert (
                rel.expression_evaluation()["strategy_trends"][key]["trend"]
                == {7: "declining", 9: "stable", 11: "improving"}[i]
            )


def test_only_last_prerequisite_counts_as_an_unlock(tmp_path):
    topics = (
        ResearchTopic("base", "base", priority=1),
        ResearchTopic("extra", "extra"),
        ResearchTopic("child", "child", requires=("base", "extra")),
        ResearchTopic("later", "later", requires=("child",)),
    )
    ctx = context()
    k = make(tmp_path, topics=topics, provider=MockRetriever(sources("base") + sources("extra")))
    first = k.tick(ctx)
    assert first["status"] == "promoted" and first["unlocked"] == 0
    second = k.tick(ctx)
    assert second["status"] == "promoted" and second["unlocked"] == 1
    assert k.research_evaluation()["unlocked"] == 1
