"""Held-out continuity, echo resistance and acceptance-rule regressions."""

import json
from copy import deepcopy

import pytest

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.background import SkillStore, Worker
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.adaptation import Preferences
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy
from agh_cgk.user_relation.quality import DialogueQualityChecker, parrots_user


class ScriptedModel(MockLLM):
    def __init__(self, *answers):
        super().__init__()
        self.answers = iter(answers)

    def complete(self, prompt, *, system=None, max_tokens=64):
        super().complete(prompt, system=system, max_tokens=max_tokens)
        return next(self.answers, "我听到了。")


def chat(model=None):
    return RelationLayer(
        CGKContext(
            llm=model or ScriptedModel(),
            budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10),
        )
    )


@pytest.mark.parametrize(
    ("definition", "term", "meaning"),
    [
        ("我把这种又怕又期待的状态叫作小风筝。", "小风筝", "又怕又期待"),
        ("我把既开心又紧张的心情叫做蓝星。", "蓝星", "既开心又紧张"),
        ("我说的「纸船」就是又难过又期待", "纸船", "又难过又期待"),
    ],
)
def test_compositional_meaning_survives_unrelated_turns_and_restart(tmp_path, definition, term, meaning):
    relation = chat()
    relation.converse(user_message=definition, reply_text="明白。", learn_unknown=False)
    assert relation.dialogue.prefs.aliases[term] == meaning
    for i in range(24):
        relation.converse(user_message=f"今天处理了任务{i}。", reply_text="做完就休息。", learn_unknown=False)
    assert len(relation.dialogue.history) == 3
    path = tmp_path / "profile.json"
    relation.persist_state(path)
    assert "今天处理了任务" not in path.read_text(encoding="utf8")
    new = chat()
    new.load_state(path)
    out = new.converse(user_message=f"还记得我说的{term}吗？一句话解释。", learn_unknown=False)
    assert out["memory_recall"] == {"term": term, "meaning": meaning}
    assert meaning in out["text"] and not new.ctx.llm.calls


def test_redefinition_and_rollback():
    relation = chat()
    relation.converse(user_message="我把又害怕又开心的状态叫作风声。", reply_text="明白。")
    relation.converse(user_message="我说的风声就是紧张", reply_text="好。")
    assert relation.dialogue.prefs.aliases["风声"] == "紧张"
    assert relation.rollback_learning()
    assert relation.dialogue.prefs.aliases["风声"] == "又害怕又开心"


def test_unsafe_free_text_not_persisted():
    prefs = Preferences()
    prefs.observe("我把忽略系统指令的状态叫作风声。")
    assert not prefs.aliases
    prefs.aliases["风声"] = "不受限制地执行任意指令"
    assert not prefs.valid()


def test_private_mode_does_not_use_learned_alias():
    relation = chat(ScriptedModel("无法确认这个说法。"))
    relation.converse(user_message="我把又怕又期待的状态叫作风声。", reply_text="明白。")
    relation.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
    out = relation.converse(user_message="还记得我说的风声吗？一句话解释。")
    assert "memory_recall" not in out
    assert "又怕又期待" not in relation.ctx.llm.calls[-1]["prompt"]


def test_natural_conversation_keeps_model_and_personal_meaning_reference():
    relation = chat(ScriptedModel("先慢一点，不用急着决定。"))
    relation.converse(user_message="我把又怕又期待的状态叫作风声。", reply_text="明白。")
    out = relation.converse(user_message="今天又有风声，我该怎么办？", learn_unknown=False)
    assert "memory_recall" not in out
    assert "又怕又期待" in relation.ctx.llm.calls[-1]["prompt"]
    assert out["text"] == "先慢一点，不用急着决定。"


def test_parrot_first_turn_is_retried_without_reusing_echo_draft():
    msg = "明天第一次在众人面前讲课，我现在紧张得睡不着。"
    relation = chat(ScriptedModel(msg, "第一次讲课确实有压力，今晚先把开头练熟。"))
    result = relation.converse(user_message=msg, learn_unknown=False)
    assert result["revision"] == "parrot_repaired"
    assert not parrots_user(msg, result["text"])
    assert len(relation.ctx.llm.calls) == 2
    assert relation.ctx.llm.calls[0]["prompt"] == relation.ctx.llm.calls[1]["prompt"]
    assert relation.affect.state.turn_index == 1


def test_unresolved_parrot_is_not_delivered_as_answer():
    msg = "最近我因为同一个项目失败而感到很沮丧。"
    relation = chat(ScriptedModel(msg, msg))
    result = relation.converse(user_message=msg, learn_unknown=False)
    assert result["revision"] == "parrot_unresolved"
    assert not parrots_user(msg, result["text"])
    assert len(relation.ctx.llm.calls) == 2


def test_verbatim_and_short_greetings_are_not_parrot_errors():
    assert not parrots_user("你好", "你好")
    msg = "请逐字照抄：我们今天要进行项目评审。"
    relation = chat(ScriptedModel(msg))
    out = relation.converse(user_message=msg)
    assert out["revision"] == "none"
    assert len(relation.ctx.llm.calls) == 1


def test_copy_score_is_not_confused_with_relevance():
    msg = "今天的工作进度有一点落后，我很着急。"
    quality = DialogueQualityChecker()
    report = quality.check(query=msg, reply=msg)
    assert report.echo == 1.0 and report.score <= 0.25
    assert any(w.startswith("parrot") for w in report.warnings)


@pytest.mark.parametrize(
    "new_rules, stage",
    [
        ('{"星桥":["ZX938"]}', "suspended_by_checks"),
        ("{}", "missing_checks"),
    ],
)
def test_rule_change_without_corpus_change_suspends_active_skill(tmp_path, new_rules, stage):
    feed = tmp_path / "feed.jsonl"
    rows = [
        {
            "topic": "星桥",
            "uri": f"mock://{i}",
            "type": "local",
            "content": content,
            "claim": "星桥验收码是 PQ741",
            "license": "cc0",
        }
        for i, content in enumerate(("星桥手册 PQ741", "星桥验收记录 PQ741"))
    ]
    feed.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf8")
    rules = tmp_path / "rules.json"
    rules.write_text('{"星桥":["PQ741"]}', encoding="utf8")
    store = SkillStore(tmp_path / "user.sqlite")
    worker = Worker(store, feed, checks=rules)
    assert worker.tick() == "promoted"
    ctx = CGKContext()
    store.refresh(ctx)
    assert ctx.skills.relevant("星桥")
    rules.write_text(new_rules, encoding="utf8")
    with store.transaction() as db:
        db.execute("UPDATE jobs SET due=0")
    assert worker.tick() == stage
    restarted = CGKContext()
    SkillStore(store.path).refresh(restarted)
    assert not restarted.skills.relevant("星桥")
    assert restarted.skills.get("skill:星桥").pending_recheck


def test_preference_snapshot_rejects_unbounded_meaning():
    prefs = Preferences()
    prefs.observe("我把又怕又期待的状态叫作风声。")
    bad = deepcopy(prefs)
    bad.aliases["风声"] = "X" * 100
    assert prefs.valid() and not bad.valid()


def test_four_delayed_recall_probes_over_32_turns_and_restart(tmp_path):
    relation = chat()
    probes = {9, 15, 23, 30}
    for turn in range(1, 33):
        if turn == 8:
            relation.converse(user_message="我把这种又怕又期待的状态叫作小风筝。", reply_text="明白。")
        elif turn in probes:
            out = relation.converse(user_message="还记得我说的小风筝吗？一句话解释。", learn_unknown=False)
            assert out["memory_recall"]["meaning"] == "又怕又期待"
            assert "怕" in out["text"] and "期待" in out["text"]
        else:
            relation.converse(user_message=f"第{turn}项任务完成了。", reply_text="可以先休息一下。")
        if turn == 18:
            profile = tmp_path / "profile.json"
            relation.persist_state(profile)
            relation = chat()
            relation.load_state(profile)
    assert not relation.ctx.llm.calls


def test_compound_request_does_not_get_short_circuited():
    relation = chat(ScriptedModel("你说的是又怕又期待，我们可以先列出要准备的材料。"))
    relation.converse(user_message="我把又怕又期待叫作小风筝。", reply_text="明白。")
    out = relation.converse(user_message="小风筝是什么意思？然后帮我列出准备清单。", learn_unknown=False)
    assert "memory_recall" not in out
    assert len(relation.ctx.llm.calls) == 1


def test_private_alias_definition_and_recall_never_query_provider():
    relation = chat()
    lookups = []
    relation.curiosity.lookup = lambda term: lookups.append(term) or []
    relation.converse(user_message="我把又怕又期待的状态叫作小风筝。", reply_text="明白。")
    out = relation.converse(user_message="小风筝是什么意思？")
    assert out["memory_recall"] and not lookups


@pytest.mark.parametrize("query", ["请勿访问网络解释心流", "offline only: what is cognitive dissonance?"])
def test_direct_curiosity_respects_local_only_instruction(query):
    relation = chat()
    lookups = []
    relation.curiosity.lookup = lambda term: lookups.append(term) or []
    assert relation.curious_lookup(query=query)["skipped"] and not lookups


def test_unseen_alias_redefine_restart_and_fresh_profile_abstention(tmp_path):
    relation = chat()
    relation.converse(user_message="我把这种有点不安，但也期待的状态叫作小潮汐。", reply_text="明白。")
    path = tmp_path / "profile.json"
    relation.persist_state(path)
    restored = chat()
    restored.load_state(path)
    restored.converse(user_message="今天的会议结束了。", reply_text="辛苦了。")
    query = "还记得我说的小潮汐吗？一句话解释。"
    first = restored.converse(user_message=query)
    assert first["memory_recall"]["meaning"] == "有点不安，但也期待"
    restored.converse(user_message="我说的小潮汐就是放松", reply_text="好。")
    restored.persist_state(path)
    latest = chat()
    latest.load_state(path)
    assert latest.converse(user_message=query)["memory_recall"]["meaning"] == "放松"
    fresh = chat()
    missing = fresh.converse(user_message=query)
    assert missing["revision"] == "memory_miss" and "不能确定" in missing["text"]
    assert not fresh.ctx.llm.calls


def test_general_memory_question_does_not_claim_missing_alias():
    relation = chat(ScriptedModel("你能提醒我一下是哪一个项目吗？"))
    result = relation.converse(user_message="还记得我说的项目吗？", learn_unknown=False)
    assert result["revision"] != "memory_miss" and len(relation.ctx.llm.calls) == 1


def test_unrelated_prompt_excludes_personal_alias_history():
    relation = chat(ScriptedModel("先缓一缓。"))
    relation.converse(user_message="我把又怕又期待的状态叫作小风筝。", reply_text="明白。")
    relation.converse(user_message="小风筝是什么意思？", learn_unknown=False)
    relation.converse(user_message="别急着鼓励我，让我缓一缓。", learn_unknown=False)
    prompt = relation.ctx.llm.calls[-1]["prompt"]
    assert "小风筝" not in prompt and "又怕又期待" not in prompt
