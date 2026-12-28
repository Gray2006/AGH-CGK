from copy import deepcopy

import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation import grounding
from agh_cgk.user_relation.adaptation import DialogueMemory
from agh_cgk.user_relation.paired import PairedTrial
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy

ART = "我有点焦虑，给画展借的灯还没到。"
FALSE_TIME = "灯还没到啊，那今晚的画展布置得靠手电筒了。"
SAIL = "明天要独自驾驶帆船，我很紧张。"
FALSE_RECALL = "明天独自驾船，你刚才提到的那片水域你熟悉吗？"


@pytest.mark.parametrize(
    ("query", "answer", "expected"),
    [
        (ART, FALSE_TIME, {"time"}),
        (SAIL, FALSE_RECALL, {"attribution"}),
        ("我只想吐槽。", "你可以先写下感受。", {"advice"}),
        ("今晚要上台。", "今晚最担心的是什么？", set()),
        ("我怕黑。", "你说过怕黑。", set()),
        ("我紧张。", "我紧张。", {"echo"}),
        ("我想说点心事。", "去哪？怎么去？", {"question_load"}),
        ("我有点慌。", "你刚才说过你最担心的", {"unfinished", "attribution"}),
        ("心里很乱。", "慢慢来。", {"generic"}),
        ("担心赶不上。", "一点也不轻松。", set()),
    ],
)
def test_dimensions(query, answer, expected):
    assert grounding.issues(query, answer) == expected


@pytest.mark.parametrize(
    ("query", "first", "second"),
    [
        (ART, FALSE_TIME, "灯迟迟没到，悬着的那口气很难放下来吧。"),
        (SAIL, FALSE_RECALL, "独自掌舵，哪一步最让你没底？"),
        ("我很焦虑，先听我说就好。", "你可以先列个清单。", "你接着说，刚刚发生了什么？"),
    ],
)
def test_one_repair(query, first, second):
    r = chat(first, second, grounded_dialogue=True)
    out = r.converse(user_message=query, learn_unknown=False)
    assert out["llm_calls"] == 2
    assert out["revision"] == "grounding_repaired"
    assert out["text"] == second
    assert out["dialogue_review"]["draft"] and not out["dialogue_review"]["delivered"]


def test_second_unsupported_rejected_and_flagged():
    r = chat(FALSE_TIME, "那就明天再联系对方。", grounded_dialogue=True)
    out = r.converse(user_message=ART, learn_unknown=False)
    assert out["llm_calls"] == 2 and out["dialogue_review"]["fallback"]
    assert "明天" not in out["text"] and "今晚" not in out["text"]
    assert "fallback" in r.dialogue.outcomes.rows[out["response_id"]]["flags"]


def test_no_retry_still_omits_invented_time():
    r = chat("等着这盏灯，心里悬着。今晚就得布展了。", grounded_dialogue=True)
    out = r.converse(user_message=ART, learn_unknown=False, retry_repetition=False)
    assert out["llm_calls"] == 1 and out["text"] == "等着这盏灯，心里悬着。"
    assert out["revision"] == "grounding_trimmed"


def test_durable_closing_no_raw_history(tmp_path):
    r = chat("第一次上场，想稳住节奏挺难的，慢慢来。", grounded_dialogue=True)
    r.converse(user_message="我第一次上场好紧张。", learn_unknown=False, retry_repetition=False)
    path = tmp_path / "profile.json"
    r.persist_state(path)
    assert "稳住节奏" not in path.read_text(encoding="utf-8")
    restored = chat("一个人扛着进度确实累，慢慢来。", grounded_dialogue=True)
    restored.load_state(path)
    out = restored.converse(user_message="我加班好累。", learn_unknown=False, retry_repetition=False)
    assert out["text"] == "一个人扛着进度确实累。"
    assert out["dialogue_review"]["draft"] == ["repetition"]
    assert not out["dialogue_review"]["delivered"]
    assert out["llm_calls"] == 1


def test_trace_is_optional_validated_and_private():
    r = chat("还有哪件事让你放心不下？", grounded_dialogue=True)
    out = r.converse(user_message=ART, learn_unknown=False)
    state = r.dialogue.export()
    bad = deepcopy(state)
    bad["review_traces"][out["response_id"]]["parts"] = ["original reply"]
    with pytest.raises(ValueError):
        DialogueMemory.restore(bad)
    del state["review_traces"]
    assert not DialogueMemory.restore(state).review_traces
    r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    before = deepcopy(r.dialogue.review_traces)
    assert "dialogue_review" not in r.converse(user_message=ART)
    assert r.dialogue.review_traces == before


def test_explicit_verbatim_and_default():
    for opts in ({"grounded_dialogue": True}, {}):
        r = chat(FALSE_TIME, **opts)
        out = r.converse(user_message=ART, style="verbatim" if opts else "normal", learn_unknown=False)
        assert "dialogue_review" not in out and out["text"] == FALSE_TIME


def _discover():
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
        *answers,
        "哪一段最棘手？",
        "你还在意哪个环节？",
        "我在听。",
        grounded_dialogue=True,
        longitudinal_feedback=True,
        focused_context=True,
    )
    for i, topic in enumerate(["画展", "体育课", "赛车", "阅览室", "电影", "木工", "排练", "攀岩"]):
        out = r.converse(user_message=f"我在为{topic}的事紧张。", learn_unknown=False, retry_repetition=False)
        assert r.paired_trial is None
        r.feedback(out["response_id"], "liked" if i % 2 == 0 else "disliked")
    return r


def pairs(phase):
    return [
        (
            f"{x}的{phase}让我有点担心。",
            f"你担心{x}吗？要聊{phase}吗？",
            f"关于{x}的{phase}，最在意的是什么？",
            "candidate",
        )
        for x in ["吉他", "钢琴", "小号", "风琴"]
    ]


def test_autonomous_nomination_two_rounds_and_attributed_pause():
    r = _discover()
    t = r.paired_trial
    assert t.report()["axes"] == ["question_load"] and t.report()["length_limit"] is None
    assert t.status == "pending"
    assert t.review(pairs("独奏")) == "pending"
    with pytest.raises(ValueError):
        t.review(pairs("独奏"))
    assert t.review(pairs("录音")) == "verified"
    for i in ["学车", "备考"]:
        out = r.converse(user_message=f"我在为{i}的事紧张。", learn_unknown=False, retry_repetition=False)
        assert out["paired_trial_applied"]
        r.feedback(out["response_id"], "disliked")
        r.feedback(out["response_id"], "disliked")
        if i == "学车":
            assert t.status == "verified"
    assert t.status == "paused" and t.report()["reason"] == "negative_streak"


def test_withdrawn_source_invalidates_trial():
    r = _discover()
    assert r.rollback_learning()
    assert r.paired_trial.report()["reason"] == "source_withdrawn"


def test_host_vote_cannot_hide_harm_or_duplicate_evidence():
    t = _discover().paired_trial
    batch = pairs("合奏")
    batch[0] = ("我在为画展的事紧张！", "原回答。", "另一个回答。", "candidate")
    with pytest.raises(ValueError):
        t.review(batch)
    assert not t.report()["rounds"]
    batch[0] = (ART, "等灯让人着急。", FALSE_TIME, "candidate")
    assert t.review(batch) == "paused"
    assert t.report()["reason"] == "unsupported_or_unwanted"


def test_distinct_dimensions_not_averaged():
    t = _discover().paired_trial
    batch = pairs("考级")
    batch[0] = (ART, "没收到灯。", "灯在哪里？你问了谁？", "candidate")
    assert t.review(batch) == "paused"
    assert t.report()["reason"] == "target_missed"


def test_no_signal_and_equal_lengths():
    with pytest.raises(ValueError):
        PairedTrial([(str(i), f"这是第{i}个例子。", i % 2 == 0) for i in range(8)])


def test_recycled_winner_rejected_even_with_unanimous_votes():
    t = _discover().paired_trial
    assert t.review([(prompt, base, "好。", "candidate") for prompt, base, _, _ in pairs("比赛")]) == "paused"
    assert t.report()["reason"] == "recycled_answer"


def test_unfinished_winner_rejected():
    t = _discover().paired_trial
    batch = pairs("练习")
    batch[0] = (ART, "你一直在等那盏灯。", "那盏灯怎么还", "candidate")
    assert t.review(batch) == "paused"
    assert t.report()["reason"] == "invalid_delivery"


def test_question_pressure_signal_before_and_after_restore(tmp_path):
    r = _discover()
    path = tmp_path / "profile"
    r.persist_state(path)
    restored = chat(grounded_dialogue=True, longitudinal_feedback=True)
    restored.load_state(path)
    assert restored.paired_trial is None
    assert PairedTrial.discover(restored.dialogue, "anxiety").report() == r.paired_trial.report()
    assert PairedTrial.discover(restored.dialogue, "joy") is None


def test_declines_out_of_scope_feedback():
    r = _discover()
    t = r.paired_trial
    t.review(pairs("登台"))
    t.review(pairs("排练"))
    assert t.status == "verified"
    for tag in ["小鸟", "风筝"]:
        out = r.converse(user_message=f"看见{tag}我特别开心。", learn_unknown=False, retry_repetition=False)
        assert not out["paired_trial_applied"]
        r.feedback(out["response_id"], "disliked")
    assert t.status == "verified"


def test_trial_shorter_but_fails_to_meet_target():
    t = PairedTrial([(str(i), "短" * 18 if i % 2 else "长" * 36, bool(i % 2)) for i in range(8)])
    assert (
        t.review([(f"紧张的事{i}", "试着说说。", f"第{i}次" + "字" * 20 + "。", "candidate") for i in range(4)])
        == "paused"
    )
    assert t.report()["reason"] == "target_missed"


def test_each_signal_can_veto():
    t = _discover().paired_trial
    b = pairs("和声")
    b[0] = (ART, "等灯让人着急。", "你怎么想？能说说吗？", "candidate")
    b[1] = ("我担心迟到。", "出门前最担心哪一步？", "太早了吗？还是堵车？", "candidate")
    b[2] = ("天黑了，我好害怕。", "外面有灯吗？", "你怕什么？谁在外面？", "candidate")
    assert t.review(b) == "paused"
    assert t.report()["reason"] == "dimension_regression"


@pytest.mark.parametrize(
    ("query", "draft"),
    [
        ("我第一次给花浇水，很紧张。", "你肯定是因为上次浇太多才担心吧。"),
        ("我拍清楚了，真开心。", "拍得清楚说明你学会了憋气。"),
        ("我喜欢下雨。", "你那边的天气肯定不错。"),
        ("我比赛输了。", "这一定是因为你准备不充分。"),
    ],
)
def test_detects_unsupported_explanations(query, draft):
    assert "inference" in grounding.issues(query, draft)


@pytest.mark.parametrize(
    "text",
    [
        "这不一定是因为经验不足。",
        "也许还有别的原因。",
        "你觉得和光线有关吗？",
        "你需要的确切时间还没定。",
        "我不能肯定是这个原因。",
        "这说不定只是个巧合。",
    ],
)
def test_no_penalty_for_uncertainty(text):
    assert "inference" not in grounding.issues("我有点担心。", text)


def test_modifier_edit_is_narrow_and_does_not_spend_retry():
    r = chat("临场改稿确实让人紧张。", "排练确实需要点时间。", grounded_dialogue=True)
    r.converse(user_message="我在改稿，很紧张。", learn_unknown=False, retry_repetition=False)
    out = r.converse(user_message="排练太赶了，我很焦虑。", learn_unknown=False, retry_repetition=False)
    assert out["text"] == "排练需要点时间。" and out["llm_calls"] == 1
    assert out["dialogue_review"]["draft"] == ["repetition"]
    seen = set(grounding.signatures("这的确很难。那确实很远。"))
    for text in ("他说「这的确很难」。", "你需要的确切日期。", "必须精确实现。", "该核实的确实要核实。"):
        assert grounding.trim_echo(text, "", seen) == text


def test_first_prompt_unchanged_and_only_retry_gets_guidance():
    systems = []
    for checked in (False, True):
        r = chat("这肯定是因为你没休息好。", "等消息的时候最难熬。", grounded_dialogue=checked)
        complete = r.ctx.llm.complete

        def capture(prompt, *, system=None, max_tokens=64, source=complete):
            systems.append(system)
            return source(prompt, system=system, max_tokens=max_tokens)

        r.ctx.llm.complete = capture
        out = r.converse(user_message="我在等一封很重要的邮件，有点焦虑。", learn_unknown=False)
    assert systems[0] == systems[1] and grounding.GUIDE not in systems[0]
    assert len(systems) == 3 and grounding.GUIDE in systems[-1]
    assert out["revision"] == "grounding_repaired"
