import pytest
from test_long_term_continuity import chat

from agh_cgk.user_relation.notebook import DAY, LocalNotebook
from agh_cgk.user_relation.paired import PairedTrial


def test_ephemeral(tmp_path):
    n = LocalNotebook(tmp_path / "notes")
    r = chat(notebook=n)
    r.ctx.llm = None
    assert r.converse(user_message="记住：我喜欢在海边收集贝壳")["note_status"] == "saved"
    assert "海边" in r.converse(user_message="回忆：收集贝壳")["text"]
    assert not r.dialogue.history
    assert n.handle("更正：贝壳→我在山里采集松果", r.ctx.clock.now_ms())[0] == "updated"
    assert n.handle("回忆：贝壳", r.ctx.clock.now_ms())[0] == "missing"
    assert n.handle("忘掉：松果", r.ctx.clock.now_ms())[0] == "deleted"


@pytest.mark.parametrize("q", ["手机号是123456", "密码是hello", "这是地址", "银行卡信息", "手机 123 456"])
def test_deny(tmp_path, q):
    assert LocalNotebook(tmp_path / "n").handle("记住：" + q, 0)[0] == "blocked"


def test_local_vectors(tmp_path):
    path = tmp_path / "n"
    n = LocalNotebook(path, local_encoder=lambda s: (1, 0))
    assert n.handle("记住：修旧钟表", 0, True)[0] == "private"
    assert not path.exists()
    n.handle("记住：修旧钟表", 0)
    assert n.handle("回忆：古董计时器", 0)[0] == "recalled"
    n.handle("记住：保养老钟表", 0)
    assert n.handle("回忆：古董计时器", 0)[0] == "ambiguous"
    assert n.handle("忘掉：钟表", 0)[0] == "unresolved"
    assert n.handle("回忆：钟表", 91 * DAY)[0] == "missing"


def trial():
    return PairedTrial([(str(i), "长" * 50 if i % 2 else "短" * 20, i % 2 == 0) for i in range(8)])


def batch(k, winner="candidate"):
    return [(f"新问题{k}{i}", f"旧回答{k}{i}。", f"新回答{k}{i}。", winner) for i in range(4)]


def test_holdout():
    t = trial()
    assert t.review(batch(1)) == "pending"
    with pytest.raises(ValueError):
        t.review(batch(1))
    assert t.review(batch(2)) == "verified"
    t.feedback(False)
    t.feedback(False)
    assert t.status == "paused"
    assert trial().review(batch(3, "tie")) == "paused"


def test_active_prompt_and_rollback():
    t = trial()
    t.review(batch(1))
    t.review(batch(2))
    r = chat("最担心哪个环节？", "先从熟悉的部分开始吧。", paired_trial=t, focused_context=True)
    systems = []
    original = r.ctx.llm.complete

    def capture(prompt, **kwargs):
        systems.append(kwargs["system"])
        return original(prompt, **kwargs)

    r.ctx.llm.complete = capture
    r.converse(user_message="我明天上台很紧张。", learn_unknown=False)
    assert t.instruction() in systems[0]
    t.feedback(False)
    t.feedback(False)
    systems.clear()
    r.converse(user_message="我很焦虑。", learn_unknown=False)
    assert t.instruction() not in systems[0]


def test_clock_and_expiry(tmp_path):
    n = LocalNotebook(tmp_path / "notes")
    n.handle("记住：给旧相机换镜头", DAY)
    assert n.handle("回忆：旧相机", 0)[0] == "missing"
    assert n.handle("回忆：旧相机", DAY)[0] == "recalled"
    assert n.handle("回忆：旧相机", 92 * DAY)[0] == "missing"
