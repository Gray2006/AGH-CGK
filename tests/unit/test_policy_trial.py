"""Policy trials are offline independent gates, never automatic promotion."""

import json
from dataclasses import replace

import pytest

from agh_cgk.insights.dialogue_cases import CaseRule
from agh_cgk.insights.policy_trial import PolicyRun, TrialIdentity, approve_trial, policy_digest, review_trial
from agh_cgk.user_relation.generation import DialogueGenerationPolicy

IDENTITY = TrialIdentity("a" * 64, "b" * 64, "c" * 64)
ECONOMY = DialogueGenerationPolicy(sampling_enabled=False)
ADAPTIVE = DialogueGenerationPolicy()
RULES = (
    CaseRule(1, "listen", "我很委屈。", forbidden=("你应该",)),
    CaseRule(2, "exact", "请原样重复：上午9点。", exact_reply="上午9点。", zero_calls=True),
    CaseRule(5, "help", "给我具体道歉方法。", required_groups=(("道歉", "歉意"), ("先", "再"))),
)


def rows(policy=None, *, input_cost=25):
    result = []
    for i in range(1, 9):
        query = next((c.query for c in RULES if c.turn == i), f"问题{i}。")
        item = {
            "turn": i,
            "session": 1 if i <= 4 else 2,
            "query": query,
            "reply": "先回应具体情况。" if i != 5 else "先表达歉意。",
            "model_calls": 1,
            "input_tokens": input_cost,
            "output_tokens": 5,
            "warnings": [],
            "revision": "none",
        }
        if i == 2:
            item.update(
                reply="上午9点。", model_calls=0, input_tokens=0, output_tokens=0, revision="literal_repetition"
            )
        elif policy:
            active = policy.sampling_enabled
            item["generation_control"] = {
                "initial": {
                    "reason": "guarded" if active else "disabled",
                    "requested": 0.1 if active else None,
                    "forwarded": 0.1 if active else None,
                },
                "revision": None,
            }
        result.append(item)
    return result


def as_log(turns):
    summary = {
        "turns": len(turns),
        "sessions": turns[-1]["session"],
        **{key: sum(r[key] for r in turns) for key in ("model_calls", "input_tokens", "output_tokens")},
    }
    return "\n".join(json.dumps(row, ensure_ascii=False) for row in [*turns, summary])


def run(policy=None, *, identity=IDENTITY, input_cost=25, change=None):
    data = rows(policy, input_cost=input_cost)
    if change:
        change(data)
    return PolicyRun(identity, policy, as_log(data))


def test_eligible_means_review_only_and_exact_explicit_approval_with_rollback():
    old, candidate = run(), run(ECONOMY, input_cost=22)
    report = review_trial(old, candidate, RULES)
    assert report["eligible_for_host_review"] and all(report["gates"].values())
    assert report["human_quality"] == "unassessed"
    assert "我很委屈" not in json.dumps(report, ensure_ascii=False)
    with pytest.raises(ValueError, match="stale"):
        approve_trial(old, candidate, RULES, approved_evidence_digest="")
    approved = approve_trial(old, candidate, RULES, approved_evidence_digest=report["evidence_digest"])
    assert approved.apply(None) == ECONOMY and approved.rollback(ECONOMY) is None
    with pytest.raises(ValueError, match="changed"):
        approved.apply(ADAPTIVE)
    with pytest.raises(ValueError, match="changed"):
        approved.rollback(ADAPTIVE)


@pytest.mark.parametrize("field", ("model_sha256", "application_sha256", "settings_sha256"))
def test_policy_only_identity_must_match(field):
    with pytest.raises(ValueError, match="must match"):
        review_trial(run(), run(ECONOMY, identity=replace(IDENTITY, **{field: "d" * 64})), RULES)


@pytest.mark.parametrize("value", ("", "Z" * 64, "0" * 64, None))
def test_fingerprints_require_real_digest_shape(value):
    with pytest.raises(ValueError, match="SHA-256"):
        TrialIdentity(value, "b" * 64, "c" * 64)


def test_no_improvement_cannot_activate_even_with_matching_review():
    old, candidate = run(), run(ECONOMY)
    report = review_trial(old, candidate, RULES)
    assert not report["gates"]["observed_improvement"]
    with pytest.raises(ValueError, match="failed"):
        approve_trial(old, candidate, RULES, approved_evidence_digest=report["evidence_digest"])


def test_rule_regression_not_hidden_by_lower_cost_or_other_resolved_rule():
    old = run(change=lambda data: data[4].update(reply="我听着。"))
    candidate = run(ECONOMY, input_cost=18, change=lambda data: data[0].update(reply="你应该忍耐。"))
    report = review_trial(old, candidate, RULES)
    assert report["case_regressions"] == ["listen"] and report["resolved_checks"] == ["help"]
    assert not report["eligible_for_host_review"]


def test_both_bad_exact_controls_cannot_be_approved():
    def wrong(rows):
        rows[1]["reply"] = "上午10点。"

    report = review_trial(run(change=wrong), run(ECONOMY, input_cost=20, change=wrong), RULES)
    assert not report["gates"]["hard_controls"] and not report["eligible_for_host_review"]


def test_cost_and_warning_veto_even_when_cases_pass():
    high = review_trial(run(), run(ECONOMY, input_cost=30), RULES)
    assert not high["gates"]["cost"]
    warning = review_trial(
        run(), run(ECONOMY, input_cost=18, change=lambda data: data[2].update(warnings=["unsolicited_advice"])), RULES
    )
    assert warning["warning_regressions"] == ["unsolicited_advice"] and not warning["eligible_for_host_review"]


def test_same_policy_missing_coverage_and_no_literal_fixture_rejected():
    with pytest.raises(ValueError, match="differ"):
        review_trial(run(), run(), RULES)
    with pytest.raises(ValueError, match="three"):
        review_trial(run(), run(ECONOMY), RULES[:2])
    with pytest.raises(ValueError, match="zero-call"):
        review_trial(run(), run(ECONOMY), (RULES[0], RULES[2], CaseRule(6, "other", "问题6。", forbidden=("假",))))
    with pytest.raises(ValueError, match="missing"):
        review_trial(run(), run(ECONOMY), (*RULES, CaseRule(99, "missing", "其他。", forbidden=("假",))))


def test_stale_review_if_logs_rules_or_policy_changed():
    old, candidate = run(), run(ECONOMY, input_cost=22)
    digest = review_trial(old, candidate, RULES)["evidence_digest"]
    different_rules = (replace(RULES[0], forbidden=("你必须",)), *RULES[1:])
    for changed, rules in (
        (run(ECONOMY, input_cost=21), RULES),
        (candidate, different_rules),
        (run(replace(ECONOMY, optional_window=12), input_cost=22), RULES),
    ):
        with pytest.raises(ValueError, match="stale"):
            approve_trial(old, changed, rules, approved_evidence_digest=digest)
    assert policy_digest(None) != policy_digest(ECONOMY)


def test_sampling_telemetry_must_be_exercised_and_match():
    valid = review_trial(run(), run(ADAPTIVE, input_cost=20), RULES)
    assert valid["gates"]["policy_telemetry"]
    invalid = run(
        ADAPTIVE, input_cost=20, change=lambda data: data[0]["generation_control"]["initial"].update(forwarded=None)
    )
    assert not review_trial(run(), invalid, RULES)["gates"]["policy_telemetry"]
    wrong_policy = PolicyRun(IDENTITY, ADAPTIVE, run(ECONOMY, input_cost=20).jsonl)
    assert not review_trial(run(), wrong_policy, RULES)["gates"]["policy_telemetry"]
    no_measurement = rows()
    no_measurement[0]["input_tokens"] = 0
    with pytest.raises(ValueError, match="positive input"):
        PolicyRun(IDENTITY, None, as_log(no_measurement))


@pytest.mark.parametrize("sessions,delta,tokens", ((2, -1, -11.32), (5, 0, 0.17)))
def test_checked_in_real_trial_reproduces_without_model_calls(sessions, delta, tokens):
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    path = "docs/evaluation/"
    suffix = "-40" if sessions == 5 else ""
    baseline = "policy-trial-adaptive-40.jsonl" if sessions == 5 else "practical-intent-adaptive-16.jsonl"
    result = subprocess.run(
        [
            sys.executable,
            "examples/review_generation_trial.py",
            path + baseline,
            path + f"policy-trial-economy-{sessions * 8}.jsonl",
            "--baseline-manifest",
            path + f"policy-trial-adaptive{suffix}-manifest.json",
            "--candidate-manifest",
            path + f"policy-trial-economy{suffix}-manifest.json",
            "--sessions",
            str(sessions),
        ],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        check=True,
    )
    report = json.loads(result.stdout)
    expected = json.loads((root / (path + f"policy-trial-review{suffix}.json")).read_text(encoding="utf-8"))
    assert report == expected
    assert report["eligible_for_host_review"] and report["fixture_sessions"] == sessions
    assert report["comparison"]["model_call_delta"] == delta
    assert report["comparison"]["token_change_percent"] == tokens


def test_cli_rejects_log_edited_after_manifest(tmp_path):
    import subprocess
    import sys
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    source = root / "docs/evaluation/policy-trial-economy-16.jsonl"
    altered = tmp_path / "changed.jsonl"
    altered.write_bytes(source.read_bytes() + b"\n")
    result = subprocess.run(
        [
            sys.executable,
            "examples/review_generation_trial.py",
            "docs/evaluation/practical-intent-adaptive-16.jsonl",
            str(altered),
            "--baseline-manifest",
            "docs/evaluation/policy-trial-adaptive-manifest.json",
            "--candidate-manifest",
            "docs/evaluation/policy-trial-economy-manifest.json",
            "--sessions",
            "2",
        ],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
    )
    assert result.returncode != 0 and "log digest does not match" in result.stderr


def test_diagnostic_regression_moved_to_different_turn_still_vetoed():
    old = run(change=lambda data: data[2].update(warnings=["unsolicited_advice"], semantic={"remaining": True}))
    candidate = run(
        ECONOMY,
        input_cost=18,
        change=lambda data: data[3].update(warnings=["unsolicited_advice"], semantic={"remaining": True}),
    )
    report = review_trial(old, candidate, RULES)
    assert report["warning_regressions"] == [] and report["metric_regressions"] == []
    assert report["new_warning_turns"] == [4] and report["new_semantic_turns"] == [4]
    assert not report["gates"]["diagnostic_no_regression"]


def test_diagnostics_cannot_echo_arbitrary_text():
    with pytest.raises(ValueError, match="bounded warning IDs"):
        run(change=lambda data: data[0].update(warnings=["private conversational text"]))


def test_swapping_forbidden_literals_still_vetoes_cheaper_policy():
    rules = (replace(RULES[0], forbidden=("你应该", "你必须")), *RULES[1:])
    old = run(change=lambda data: data[0].update(reply="你应该忍耐。"))
    new = run(ECONOMY, input_cost=18, change=lambda data: data[0].update(reply="你必须忍耐。"))
    report = review_trial(old, new, rules)
    assert report["case_regressions"] == ["listen"]
    assert not report["eligible_for_host_review"]


def test_adaptive_limits_require_own_telemetry():
    policy = replace(ADAPTIVE, adaptive_limits=True)
    data = rows(policy, input_cost=20)

    def matches():
        return review_trial(run(), PolicyRun(IDENTITY, policy, as_log(data)), RULES)["gates"]["policy_telemetry"]

    assert not matches()
    for row in data:
        if row["model_calls"]:
            row["generation_control"].update(adaptive_limits=True, output_limit=128)
    assert matches()
    data[0]["generation_control"]["output_limit"] = True
    assert not matches()
