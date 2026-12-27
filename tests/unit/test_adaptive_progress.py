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
