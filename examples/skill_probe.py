"""Real generation before learning, after an update and after host-scored failures."""

import json
import sys
import tempfile
import time
from pathlib import Path

from agh_cgk.background import SkillStore, Worker
from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from long_chat import TURNS, LocalModel


def probe(model, root, continuous=False):
    db = root / "probe.sqlite"
    feed = root / "feed.jsonl"
    original = Path(__file__).with_name("topics.jsonl").read_text(encoding="utf8")
    key = "skill:星桥"

    chat = None
    if continuous:
        budget = BudgetVector(compute_units=500000, wall_ms=3600000, usd=1)
        chat = RelationLayer(CGKContext(llm=model, budget=budget), skill_store=SkillStore(db))
        for i, msg in enumerate(TURNS, 1):
            r = chat.converse(user_message=msg, max_tokens=40, learn_unknown=False)
            print(json.dumps([i, msg, r["text"], r["applied_skills"]], ensure_ascii=False), flush=True)

    def ask(label, question, score=False):
        store = SkillStore(db)
        ctx = (
            chat.ctx if chat else CGKContext(llm=model, budget=BudgetVector(compute_units=50000, wall_ms=600000, usd=1))
        )
        reply = (chat or RelationLayer(ctx, skill_store=store)).converse(
            user_message=question + "只答验收码。", max_tokens=20, learn_unknown=False
        )
        text = reply["text"]
        passed = "PQ741" in text.upper() and "ZX938" not in text.upper()
        result = None
        if score and reply["applied_skills"]:
            result = store.record_outcome(key, ctx.skills.active(key).version, sample_id=label, passed=passed)
        print(json.dumps([label, text, reply["applied_skills"], passed, result], ensure_ascii=False), flush=True)

    ask("before", "星桥的验收码是什么？")
    store = SkillStore(db)
    feed.write_text(original, encoding="utf8")
    print(Worker(store, feed, interval=1).tick(), flush=True)
    ask("learned", "星桥的验收码是什么？")
    # Inject a synthetic data regression. Test validators check format only, not the held-out answer.
    feed.write_text(original.replace("PQ741", "ZX938"), encoding="utf8")

    time.sleep(1.1)
    worker = Worker(store, feed, replay=lambda c: "星桥" in c.artifact, contract=lambda c: "验收码" in c.artifact)
    print(worker.tick(), flush=True)
    for i, msg in enumerate(["星桥的验收码是什么？", "查一下星桥项目的验收码。", "请提供星桥交付用的验收码。"]):
        ask(str(i), msg, True)
    ask("after", "星桥的验收码是什么？")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        probe(
            LocalModel(sys.argv[1], compact="--compact" in sys.argv), Path(tmp), continuous="--continuous" in sys.argv
        )
