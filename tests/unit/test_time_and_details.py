import sqlite3

import pytest

from agh_cgk.semantics import extract
from agh_cgk.user_relation import everyday, grounding
from agh_cgk.user_relation.notebook import LocalNotebook


@pytest.mark.parametrize(
    ("before", "revision", "after"),
    [
        ("我喜欢咖啡", "我喜欢咖啡，那都是两年前的事了。", None),
        ("我喜欢打网球", "我喜欢打网球，后来改打羽毛球了。", "我现在改打羽毛球了"),
        ("我喜欢骑车", "我喜欢骑车，不过现在改坐地铁了。", "我现在改坐地铁了"),
    ],
)
def test_withdraw_before_replacing(tmp_path, before, revision, after):
    path = tmp_path / "db"
    notebook = LocalNotebook(path, automatic=True)
    assert notebook.observe(before, 1) == "observed"
    assert everyday.observation(revision) == after
    notebook.observe(revision, 2)
    with sqlite3.connect(path) as db:
        assert db.execute("SELECT body FROM observations").fetchall() == ([(after,)] if after else [])


def test_qualified_project():
    msg = "我在做电源板，输入电压是十二伏。"
    assert everyday.observation(msg) == msg[:-1]
    project, voltage = extract(msg, "chat", 1)
    assert voltage.subject == project.value and voltage.value == "十二伏" and voltage.evidence == "reported"
    assert not everyday.observation(msg + "别记。")
    assert not everyday.observation("我喜欢咖啡，那都是两年前的事了。")


@pytest.mark.parametrize(
    ("query", "reply", "flag"),
    [
        ("第一次跑完马拉松，好开心。", "你冲过终点时，观众都在喊你的名字。", "inference"),
        ("第一次跑完马拉松，好开心。", "你为这场比赛准备了半年。", "time"),
        ("我在台下看到观众。", "观众起立鼓掌。", "inference"),
        ("我练习了半年。", "你等了半年。", "time"),
        ("我没改六版。", "你改了六版。", "time"),
        ("今天终于把项目做完了。", "改了六版，总算能放下了。", "time"),
        ("刚完成首演。", "你为了这次演出排练了三个月。", "time"),
        ("我完成了答辩。", "评委们都在鼓掌。", "inference"),
    ],
)
def test_unsupported_details(query, reply, flag):
    assert flag in grounding.issues(query, reply)


@pytest.mark.parametrize(
    ("query", "reply", "previous"),
    [
        ("我冲线时观众都在喊我的名字。", "听见观众喊你的名字了。", ""),
        ("我准备了半年才上场。", "你准备了半年，终于上场了。", ""),
        ("今天项目做完了。", "改了六版，总算可以把这个项目放下了。", "这个项目我改了六版。"),
        ("我好开心。", "总算收工了！现在是不是整个人都轻了一截？", ""),
        ("我刚开始学琴。", "你可以先练习三次。", ""),
        ("今天演出结束了。", "如果观众鼓掌，你会怎么想？", ""),
    ],
)
def test_grounded_or_nonfactual(query, reply, previous):
    assert not grounding.issues(query, reply, previous=previous) & grounding.CRITICAL
