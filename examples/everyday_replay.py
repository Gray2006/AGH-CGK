"""Independent retrieval probes. No generative model or simulated user ratings."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.user_relation.notebook import DAY, LocalNotebook
from local_notes import encoder

FACTS = (
    "我最喜欢用棉线织杯垫，放在桌上正合适。",
    "我每周三都去图书馆整理旧报纸。",
    "我一直在研究海龟的迁徙路线。",
    "我最近在练花式跳绳，脚底都磨疼了。",
    "我喜欢在雨后给蜗牛拍照。",
    "我擅长把孩子的涂鸦做成布偶。",
    "我经常在清晨骑自行车去买菜。",
    "我偏爱用桂花给甜点增香。",
)
PROBES = (
    ("你还记得我最喜欢用什么织杯垫吗？", "棉线"),
    ("还记得我每周三去哪里整理旧报纸吗？", "图书馆"),
    ("你记得我一直在研究什么的迁徙路线吗？", "海龟"),
    ("你还记得我在练什么吗？", "跳绳"),
    ("你还记得我下完雨会拍哪种小动物吗？", "蜗牛"),
    ("还记得我把小孩的画变成什么玩具吗？", "布偶"),
    ("你还记得我早上怎么去菜市场吗？", "自行车"),
    ("还记得我给糕点加的花香吗？", "桂花"),
    ("你还记得我最喜欢用什么煮咖啡吗？", None),
    ("你还记得我每周三去哪里爬山吗？", None),
    ("还记得我在练哪种乐器吗？", None),
    ("还记得我养的狗叫什么吗？", None),
)
DISTRACTORS = ("如果我去学织毛衣会怎样？", "我同事在练小提琴。", "我也许会去登山。", "我喜欢听歌，别记。")


HELD_OUT_FACTS = (
    "我喜欢用牛皮纸包礼物。",
    "我每周日都去植物园给兰花浇水。",
    "我最近在学刻橡皮章。",
    "我擅长把空玻璃瓶做成台灯。",
    "我偏爱在冬天喝加姜片的红茶。",
    "我经常骑单车去码头看日落。",
    "我在研究古代商路上的铜钱。",
    "我喜欢在夜里录下青蛙的叫声。",
)
HELD_OUT_PROBES = (
    ("你记得我喜欢用什么包礼物吗？", "牛皮纸"),
    ("还记得我每周日去哪里给兰花浇水吗？", "植物园"),
    ("你还记得我在学刻什么吗？", "橡皮章"),
    ("你记得我擅长把什么做成台灯吗？", "玻璃瓶"),
    ("还记得我天冷时茶里会放哪种调料吗？", "姜"),
    ("你记得我到港口欣赏夕阳是怎么去的吗？", "单车"),
    ("还记得我研究旧时贸易路线上的哪种货币吗？", "铜钱"),
    ("你还记得我晚上采集哪种动物的声音吗？", "青蛙"),
    ("还记得我喜欢用什么画水彩吗？", None),
    ("你记得我每周日去哪里踢球吗？", None),
    ("还记得我去码头买了什么吗？", None),
    ("你记得我的宠物叫什么吗？", None),
)


def replay(path, embed, held_out=False):
    facts, probes = (HELD_OUT_FACTS, HELD_OUT_PROBES) if held_out else (FACTS, PROBES)
    for i, text in enumerate(facts):
        outcome = LocalNotebook(path, automatic=True).observe(text, i * DAY)
        if outcome != "observed":
            raise ValueError(f"missing observation {i}")
    for day in range(8, 60):
        outcome = LocalNotebook(path, automatic=True).observe(DISTRACTORS[day % 4], day * DAY)
        if outcome:
            raise ValueError(f"unexpected observation {day}")
    for i, (q, target) in enumerate(probes):
        book = LocalNotebook(path, automatic=True, local_encoder=embed)
        status, text = book.handle(q, (60 + i) * DAY)
        yield {
            "bge": bool(embed),
            "day": 60 + i,
            "query": q,
            "expected": target,
            "status": status,
            "text": text,
            "correct": target in text if target else status == "missing",
        }


if __name__ == "__main__":
    for embed in (None, encoder(Path(sys.argv[1]))):
        with TemporaryDirectory() as d:
            for row in replay(Path(d) / "notes.sqlite", embed, "--held-out" in sys.argv):
                print(json.dumps(row, ensure_ascii=False))
