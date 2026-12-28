"""Local Chinese retrieval test using Xenova/bge-small-zh-v1.5."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.user_relation.notebook import DAY, LocalNotebook

DATA = (
    ("我想把爷爷的旧收音机修好，听听他小时候的广播", "祖父那台收音机的用途"),
    ("我在学用蓝晒工艺印出植物标本的轮廓", "我学的植物印染方法"),
    ("每周三我会去社区教老人用智能手机挂号", "社区里教长辈预约看病"),
    ("我和师兄约好夏天骑车去青海湖", "暑假跟谁骑行去青海"),
)
NEGATIVE = ("冬天滑雪住哪里", "我的手机维修费用")


def encoder(root):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer

    # Set the runtime-wide telemetry policy before creating any inference session.
    ort.disable_telemetry_events()
    token = Tokenizer.from_file(str(root / "tokenizer.json"))
    session = ort.InferenceSession(str(root / "model_quantized.onnx"), providers=["CPUExecutionProvider"])

    def embed(text):
        ids = np.array([token.encode(text).ids], dtype=np.int64)
        inputs = {"input_ids": ids, "attention_mask": np.ones_like(ids), "token_type_ids": np.zeros_like(ids)}
        return session.run(None, {k.name: inputs[k.name] for k in session.get_inputs()})[0][0, 0]

    return embed


def run(path, embed):
    for day, (note, _) in enumerate(DATA):
        status, _ = LocalNotebook(path).handle("记住：" + note, day * DAY)
        if status != "saved":
            print(json.dumps({"blocked": day, "bge": bool(embed)}))
    for i, (target, q) in enumerate((*DATA, *[(None, q) for q in NEGATIVE])):
        status, reply = LocalNotebook(path, local_encoder=embed).handle("回忆：" + q, (54 + i) * DAY)
        correct = target in reply if target else status == "missing"
        print(
            json.dumps(
                {"bge": bool(embed), "query": q, "status": status, "reply": reply, "correct": correct},
                ensure_ascii=False,
            )
        )


if __name__ == "__main__":
    for embed in (None, encoder(Path(sys.argv[1]))):
        with TemporaryDirectory() as d:
            run(Path(d) / "notes.db", embed)
