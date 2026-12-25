"""v0.4.1: humanizer, richer emotion labels, zero-extra-token express."""

from __future__ import annotations

from agh.contracts import BudgetVector

from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext, LearningLoop
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation import Appraisal, EmotionRenderer, humanize, strip_ai_tells


def test_strip_ai_tells_removes_machine_phrases():
    cleaned, removed = strip_ai_tells(
        "As an AI language model, the sky is blue. It is important to note that "
        "Rayleigh scattering matters. I hope this helps!"
    )
    assert "As an AI" not in cleaned
    assert "It is important to note" not in cleaned
    assert "I hope this helps" not in cleaned
    assert removed
    assert "Rayleigh scattering" in cleaned


def test_strip_ai_tells_handles_chinese_phrases():
    cleaned, removed = strip_ai_tells("作为一个 AI 助手，我认为需要注意的是，这个答案有依据。希望这能帮到你。")
    assert "作为一个" not in cleaned and "AI" not in cleaned
    assert "需要注意的是" not in cleaned
    assert removed


def test_humanize_adds_acknowledgement_without_new_claims():
    text = "That failed because the input was empty."
    out, meta = humanize(text, tone="concerned", style="short", acknowledgement=True)
    assert out.startswith(("That sounds heavy", "I hear the weight", "That's a lot"))
    assert "input was empty" in out
    assert "acknowledgement_added" in meta["notes"]


def test_humanize_does_not_double_acknowledge():
    out, _ = humanize("I hear you. It was hard.", tone="concerned", acknowledgement=True)
    assert out.lower().startswith("i hear you")


def test_renderer_accepts_new_emotion_labels_and_humanizes():
    renderer = EmotionRenderer()
    out = renderer.render(
        semantic_content=(
            "As an AI language model, As an AI, the result is correct. It is important to note that it passed."
        ),
        emotion_label="joy",
        style="short",
        lease_id="lease-1",
        response_id="r-1",
    )
    assert out.boundary_check is True
    assert "As an AI" not in out.text
    assert out.emotion_label == "joy"
    for label in ("joy", "sadness", "anger", "guilt", "curiosity", "satisfaction", "gratitude"):
        r = renderer.render(semantic_content="ok.", emotion_label=label, style="short", lease_id="l", response_id="r")
        assert r.boundary_check is True


def test_renderer_boundary_still_blocks_before_humanizing():
    renderer = EmotionRenderer()
    out = renderer.render(
        semantic_content="I am a human and you don't need a doctor.",
        emotion_label="warm",
        style="short",
        lease_id="lease-1",
        response_id="r-2",
    )
    assert out.boundary_check is False and out.text == "[boundary_blocked]"


def test_express_uses_no_llm_calls():
    ctx = CGKContext(clock=FakeClock())
    loop = LearningLoop(ctx)
    loop.retriever.add(
        __import__("agh_cgk.adapters.retrieval", fromlist=["RetrievalResult"]).RetrievalResult(
            source_uri="mock://ok", source_type="mock-web", content="direct answers help", claim="direct answers help"
        )
    )
    qid = loop.create_question(
        trigger="curiosity",
        question="q",
        expected_info_gain=0.5,
        exploration_budget=BudgetVector(compute_units=100, wall_ms=1000, usd=0.1),
    )
    loop.search_and_ingest(question_id=qid, query="direct", max_tokens=5, max_usd=0.01)
    relation = RelationLayer(ctx)
    events_before = len(ctx.store.events)
    out = relation.express(
        semantic_content="As an AI, here is the result.",
        appraisal=Appraisal(goal_congruence=0.8, agency="other", certainty=0.8),
        style="short",
    )
    assert out["boundary_check"] is True
    assert "As an AI" not in out["text"]
    new_events = list(ctx.store.events[events_before:])
    assert any(e.event_type == "emotion.appraised" for e in new_events)
    assert any(e.event_type == "dialogue.planned" for e in new_events)
    assert any(e.event_type == "response.rendered" for e in new_events)
    assert ctx.adapter.spent("rendering").compute_units > 0
    # no LLM call happened (llm is None on default context)
    assert ctx.llm is None
    assert qid
