"""Synthetic host votes only; actual RelationLayer/PairedTrial public paths."""
from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation.paired import PairedTrial
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy
from agh_cgk.user_relation.trial_restart import _digest

ROOT = Path(__file__).resolve().parents[1] / "fixtures" / "phase8_cgk"
NEGATIVE_SHA = "0746e24434e76b0b519d534f94cc3e1666b653cd8bbc0ecc4da9c6113aca7a9e"
CONTROL_SHA = "05103d880d0209c104fa5219813f3af4dee4c9e4a8d14167f7420e4faf857280"


def frozen():
    negative = (ROOT / "review-holdout.json").read_bytes()
    control = (ROOT / "review-continuation-control.json").read_bytes()
    assert hashlib.sha256(negative).hexdigest() == NEGATIVE_SHA
    assert hashlib.sha256(control).hexdigest() == CONTROL_SHA
    return json.loads(negative)["consumed_round"], json.loads(control)["rounds"]


def discover(durable=True):
    # Known public workflow fixture used for nomination only; separate frozen
    # host-assessed pairs above are validation mechanics, not actual quality.
    answers = [
        "唱歌前最难的是哪句？",
        "你准备去哪里？跟谁？",
        "上台前总要找个落脚点。",
        "海报什么时候交？要几张？",
        "跑完这一程终于能歇口气了。",
        "怎么去？几个人？",
        "这段路让你想起了什么？",
        "走哪个门？往哪边拐？",
    ]
    r = chat(
        *answers, "哪一段最棘手？", "你还在意哪个环节？", "我在听。",
        grounded_dialogue=True, longitudinal_feedback=True, focused_context=True,
        durable_paired_trials=durable,
    )
    for i, topic in enumerate(["画展", "体育课", "赛车", "阅览室", "电影", "木工", "排练", "攀岩"]):
        out = r.converse(user_message=f"我在为{topic}的事紧张。", learn_unknown=False, retry_repetition=False)
        assert r.paired_trial is None
        r.feedback(out["response_id"], "liked" if i % 2 == 0 else "disliked")
    assert r.paired_trial and r.paired_trial.status == "pending"
    return r


def fresh(*answers, durable=True):
    return chat(
        *answers, grounded_dialogue=True, longitudinal_feedback=True, focused_context=True,
        durable_paired_trials=durable,
    )


def test_legacy_default_unmodified_no_restart_key(tmp_path):
    _, controls = frozen()
    original = discover(False)
    assert original.paired_trial.review(controls["consumed"]) == "pending"
    path = tmp_path / "old"
    original.persist_state(path)
    assert "paired_trial_restart" not in json.loads(path.read_text())
    target = fresh(durable=False)
    target.load_state(path)
    assert target.paired_trial is None
    recreated = PairedTrial.discover(target.dialogue, "anxiety")
    assert recreated.review(controls["consumed"]) == "pending"
    optin = fresh()
    optin.load_state(path)
    assert optin.paired_trial is None
    assert optin.expression_evaluation()["paired_restart_guard"]["status"] == "idle"


def test_consumed_round_never_reused_two_fresh_reviews_needed(tmp_path):
    _, controls = frozen()
    r = discover()
    assert r.paired_trial.review(controls["consumed"]) == "pending"
    path = tmp_path / "profile"
    r.persist_state(path)
    original_bytes = path.read_bytes()
    raw = json.loads(path.read_text())
    fence = raw["paired_trial_restart"]
    assert len(fence["used_prompts"]) == len(fence["used_answers"]) == 4
    assert fence["previous_status"] == "pending"
    # No raw assessment pair or user prompt is added by the fence.
    for pair in controls["consumed"]:
        assert all(text not in path.read_text() for text in pair[:3])
    before = len(r.ctx.llm.calls)
    target = fresh("还有哪段让人放心不下？", "哪一项最需要照顾？")
    target.load_state(path)
    assert target.paired_trial.status == "pending" and target.paired_trial.report()["rounds"] == []
    assert target.expression_evaluation()["paired_restart_guard"]["consumed_prior_prompts"] == 4
    with pytest.raises(ValueError):
        target.paired_trial.review(controls["consumed"])
    assert target.paired_trial.report()["rounds"] == []
    assert target.paired_trial.review(controls["fresh_a"]) == "pending"
    assert target.paired_trial.review(controls["fresh_b"]) == "verified"
    assert len(r.ctx.llm.calls) == before and not target.ctx.llm.calls
    # Existing actual conversation path can only apply after two fresh reviews.
    out = target.converse(user_message="我在为朗诵的事紧张。", learn_unknown=False, retry_repetition=False)
    assert out["llm_calls"] == 1 and out["paired_trial_applied"]
    copy = tmp_path / "candidate"
    target.persist_state(copy)
    assert path.read_bytes() == original_bytes and copy.read_bytes() != original_bytes
    # Prior verified status is never granted on another restart.
    restart = fresh("只说眼下担心的地方。")
    restart.load_state(copy)
    assert restart.paired_trial.status == "pending"
    assert restart.paired_trial.report()["rounds"] == []
    assert restart.expression_evaluation()["paired_restart_guard"]["prior_status"] == "verified"
    out = restart.converse(user_message="我想说说表演前的焦虑。", learn_unknown=False, retry_repetition=False)
    assert out["llm_calls"] == 1 and not out["paired_trial_applied"]


def test_original_frozen_negative_pause_survives_restart(tmp_path):
    negative, controls = frozen()
    r = discover()
    assert r.paired_trial.review(negative) == "paused"
    assert r.paired_trial.report()["reason"] == "dimension_regression"
    path = tmp_path / "paused"
    r.persist_state(path)
    target = fresh("还有哪件事让你放不下？")
    target.load_state(path)
    assert target.paired_trial.status == "paused"
    assert target.paired_trial.report()["reason"] == "dimension_regression"
    with pytest.raises(ValueError):
        target.paired_trial.review(controls["fresh_a"])
    out = target.converse(user_message="我为演讲表演感到焦虑。", learn_unknown=False, retry_repetition=False)
    assert not out["paired_trial_applied"] and out["llm_calls"] == 1


def test_recycled_winner_new_prompt_refused_after_restart(tmp_path):
    _, controls = frozen()
    r = discover()
    assert r.paired_trial.review(controls["consumed"]) == "pending"
    path = tmp_path / "profile"
    r.persist_state(path)
    target = fresh()
    target.load_state(path)
    reused = [
        (new[0], new[1], prior[2], "candidate")
        for new, prior in zip(controls["fresh_a"], controls["consumed"], strict=True)
    ]
    assert target.paired_trial.review(reused) == "paused"
    assert target.paired_trial.report()["reason"] == "recycled_answer"


def test_source_withdrawal_blocks_automatic_rediscovery(tmp_path):
    _, controls = frozen()
    r = discover()
    assert r.paired_trial.review(controls["consumed"]) == "pending"
    assert r.rollback_learning()
    assert r.paired_trial.report()["reason"] == "source_withdrawn"
    path = tmp_path / "withdrawn"
    r.persist_state(path)
    target = fresh("眼下最紧张的是哪一段？")
    target.load_state(path)
    assert target.paired_trial is None
    assert target.expression_evaluation()["paired_restart_guard"]["reason"] == "source_changed"
    out = target.converse(user_message="我在为演出而焦虑。", learn_unknown=False, retry_repetition=False)
    assert not out["paired_trial_applied"]
    target.feedback(out["response_id"], "liked")
    assert target.paired_trial is None
    target.persist_state(tmp_path / "saved")
    assert json.loads((tmp_path / "saved").read_text())["paired_trial_restart"] == json.loads(path.read_text())[
        "paired_trial_restart"
    ]


def test_valid_source_trace_change_refused_and_no_activation(tmp_path):
    _, controls = frozen()
    r = discover()
    assert r.paired_trial.review(controls["consumed"]) == "pending"
    path = tmp_path / "profile"
    r.persist_state(path)
    raw = json.loads(path.read_text())
    rid = next(iter(raw["paired_trial_restart"]["source"]))
    raw["dialogue"]["review_traces"][rid]["length"] += 1
    bad = tmp_path / "changed"
    bad.write_text(json.dumps(raw))
    target = fresh()
    target.load_state(bad)
    assert target.paired_trial is None
    assert target.expression_evaluation()["paired_restart_guard"]["reason"] == "source_changed"


@pytest.mark.parametrize("change", ["checksum", "duplicate", "extra", "overlap"])
def test_invalid_checkpoint_rejected_before_state_publish(tmp_path, change):
    _, controls = frozen()
    r = discover()
    r.paired_trial.review(controls["consumed"])
    path = tmp_path / "profile"
    r.persist_state(path)
    raw = json.loads(path.read_text())
    fence = raw["paired_trial_restart"]
    if change == "checksum":
        fence["checksum"] = "a" * 64
    elif change == "duplicate":
        fence["used_prompts"][1] = fence["used_prompts"][0]
    elif change == "extra":
        fence["hidden"] = "untrusted"
    else:
        rid = next(iter(fence["source"]))
        fence["used_prompts"][-1] = raw["dialogue"]["review_traces"][rid]["query"]
        fence["used_prompts"].sort()
    if change != "checksum":
        fence["checksum"] = _digest({k: v for k, v in fence.items() if k != "checksum"})
    bad = tmp_path / "bad"
    bad.write_text(json.dumps(raw))
    target = fresh()
    prior = deepcopy(target.dialogue.export())
    with pytest.raises(ValueError):
        target.load_state(bad)
    assert target.dialogue.export() == prior
    assert target.paired_trial is None


def test_privacy_no_new_fence_and_private_load_no_activation(tmp_path):
    _, controls = frozen()
    r = discover()
    r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    path = tmp_path / "private-first"
    r.persist_state(path)
    assert "paired_trial_restart" not in json.loads(path.read_text())
    r.ctx.privacy = PrivacyPolicy(AuditMode.BALANCED)
    r.paired_trial.review(controls["consumed"])
    live = tmp_path / "normal"
    r.persist_state(live)
    fence = json.loads(live.read_text())["paired_trial_restart"]
    r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    # Private feedback never adds ratings or new checkpoint evidence.
    before = deepcopy(r.dialogue.rated)
    rid = next(iter(r.dialogue.moves))
    assert r.feedback(rid, "disliked")["skipped"]
    r.persist_state(path)
    assert r.dialogue.rated == before
    assert json.loads(path.read_text())["paired_trial_restart"] == fence
    target = fresh()
    target.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    target.load_state(live)
    assert target.paired_trial is None
    assert target.expression_evaluation()["skipped"]
    target.ctx.privacy = PrivacyPolicy(AuditMode.BALANCED)
    assert target.expression_evaluation()["paired_restart_guard"]["reason"] == "privacy_resume_requires_reload"
    target.load_state(live)
    assert target.paired_trial.status == "pending"


def test_history_bound_fail_closed_no_prior_approval(tmp_path):
    _, controls = frozen()
    r = discover()
    r.paired_trial.review(controls["consumed"])
    path = tmp_path / "state"
    r.persist_state(path)
    raw = json.loads(path.read_text())
    fence = raw["paired_trial_restart"]
    # Synthetic local-state corruption/bound fixture, not real evaluation.
    fence["used_prompts"] = sorted(hashlib.sha256(f"bound-{n}".encode()).hexdigest() for n in range(64))
    fence["used_answers"] = []
    fence["checksum"] = _digest({k: v for k, v in fence.items() if k != "checksum"})
    path.write_text(json.dumps(raw))
    target = fresh()
    target.load_state(path)
    assert target.paired_trial.status == "paused"
    assert target.paired_trial.report()["reason"] == "review_history_full"


def test_optin_requires_explicit_grounded_and_longitudinal():
    with pytest.raises(ValueError):
        chat(durable_paired_trials=True)
    with pytest.raises(ValueError):
        chat(grounded_dialogue=True, longitudinal_feedback=True, durable_paired_trials="yes")
    with pytest.raises(ValueError):
        chat(grounded_dialogue="yes", longitudinal_feedback=True, durable_paired_trials=True)


def test_live_source_trace_change_pauses_before_next_application():
    _, controls = frozen()
    r = discover()
    assert r.paired_trial.review(controls["consumed"]) == "pending"
    assert r.paired_trial.review(controls["fresh_a"]) == "verified"
    rid = next(iter(r.dialogue.review_traces))
    r.dialogue.review_traces[rid]["length"] += 1
    out = r.converse(user_message="我为合唱的事紧张。", learn_unknown=False, retry_repetition=False)
    assert not out["paired_trial_applied"] and out["llm_calls"] == 1
    assert r.paired_trial.report()["reason"] == "source_withdrawn"
