import hashlib
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from agh_cgk.adapters.agh_adapter import BudgetVector
from agh_cgk.adapters.llm import MockLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.user_relation.privacy import AuditMode, PrivacyPolicy
from agh_cgk.user_relation.structured_progress import HostProgressFacts


def layer(enabled=True, persisted=True):
    return RelationLayer(
        CGKContext(
            llm=MockLLM(), clock=FakeClock(), budget=BudgetVector(compute_units=100000, wall_ms=1000000, usd=10)
        ),
        progress_preferences=persisted,
        structured_progress=enabled,
        grounded_dialogue=True,
        focused_context=True,
    )


def facts(done, blocked, source_id="fixture:1"):
    digest = hashlib.sha256(
        json.dumps(
            {"done": done, "blocked": blocked, "source_id": source_id},
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        ).encode()
    ).hexdigest()
    return HostProgressFacts(done, blocked, source_id, digest, True)


class Tests(unittest.TestCase):
    def test_pairs_reloaded_scope_counterbalanced(self):
        examples = [
            (
                "做了什么",
                "还卡在哪",
                "做了什么",
                facts(("图书目录校订完毕",), ("读者访谈尚未安排",), "library:1"),
                facts(("演讲稿核对完毕",), ("礼堂未确认",), "talk:1"),
            ),
            (
                "还卡在哪",
                "做了什么",
                "还卡在哪",
                facts(("样品编号核对完成",), ("温度记录待补",), "botany:1"),
                facts(("摄影清单完成",), ("展柜玻璃未运达",), "photos:1"),
            ),
        ]
        results = []
        with tempfile.TemporaryDirectory() as tmp:
            for i, (old, new, ex, normal, expo) in enumerate(examples):
                r = layer()
                for msg in ("以后项目进展汇报时先说" + old, "以后项目进展汇报时先说" + new, "仅在展会汇报时先说" + ex):
                    assert (
                        r.converse(user_message=msg, learn_unknown=False, retry_repetition=False)[
                            "progress_preference_status"
                        ]
                        == "saved"
                    )
                assert r.ctx.store.verify() and not r.ctx.llm.calls
                saved = Path(tmp) / f"{i}.json"
                r.persist_state(saved)
                before = saved.read_bytes()
                masked = json.loads(before)
                del masked["progress_preferences"]
                absent = Path(tmp) / f"{i}-masked.json"
                absent.write_text(json.dumps(masked))
                for scope, record, expected in [("default", normal, new), ("展会", expo, ex)]:
                    for arm, src in [("present", saved), ("absent", absent)]:
                        loaded = layer()
                        loaded.load_state(src)
                        state = json.dumps(loaded._progress_preferences)
                        trace = loaded.ctx.store.verify()
                        z = loaded.structured_progress_report(facts=record, scope=scope)
                        want = (
                            ("blocked" if expected == "还卡在哪" else "completed") if arm == "present" else "completed"
                        )
                        self.assertEqual(z["order"], want)
                        self.assertEqual(z["sections"][0]["kind"], want)
                        self.assertEqual(
                            {s["kind"]: tuple(s["facts"]) for s in z["sections"]},
                            {"completed": record.done, "blocked": record.blocked},
                        )
                        self.assertEqual(z["llm_tokens"], {"in": 0, "out": 0})
                        self.assertFalse(z["preference_write"])
                        self.assertEqual(state, json.dumps(loaded._progress_preferences))
                        self.assertTrue(trace and loaded.ctx.store.verify())
                        self.assertFalse(loaded.ctx.llm.calls)
                        results.append({"family": i, "scope": scope, "arm": arm, "expected": want, "result": z})
                self.assertEqual(saved.read_bytes(), before)

    def test_override_and_revocation_do_not_write_unless_explicit(self):
        r = layer()
        r.converse(user_message="以后项目进展汇报时先说还卡在哪", learn_unknown=False)
        r.converse(user_message="仅在展会汇报时先说做了什么", learn_unknown=False)
        d = facts(("蛋糕胚烤好",), ("奶油未送达",))
        state = json.dumps(r._progress_preferences)
        self.assertEqual(
            r.structured_progress_report(facts=d, scope="default", override_order="completed")["order_source"],
            "current_override",
        )
        self.assertEqual(state, json.dumps(r._progress_preferences))
        r.converse(user_message="撤销展会汇报顺序例外", learn_unknown=False)
        self.assertEqual(r.structured_progress_report(facts=d, scope="展会")["order"], "blocked")
        r.converse(user_message="忘掉进展汇报顺序偏好", learn_unknown=False)
        self.assertEqual(r.structured_progress_report(facts=d, scope="default")["order_source"], "default_order")
        self.assertFalse(r.ctx.llm.calls)

    def test_privacy_and_default_off(self):
        d = facts(("拼图完成",), ("画框未买",))
        with self.assertRaises(PermissionError):
            layer(False).structured_progress_report(facts=d, scope="default")
        with self.assertRaises(ValueError):
            layer(True, False)
        r = layer()
        r.ctx.privacy = PrivacyPolicy(AuditMode.PRIVACY_ONLY)
        with self.assertRaises(PermissionError):
            r.structured_progress_report(facts=d, scope="default")
        self.assertFalse(r.ctx.llm.calls)

    def test_invalid_data_fail_closed(self):
        r = layer()
        d = facts(("字典整理完毕",), ("邮票未到",))
        variants = [
            (replace(d, verified=False), "default", None),
            (replace(d, receipt_sha256="bad"), "default", None),
            (replace(d, done=("假",)), "default", None),
            (facts(("同一事实",), ("同一事实",)), "default", None),
            (facts(("有\n换行",), ("未递交",)), "default", None),
            (d, "不支持", None),
            (d, "default", "invalid"),
            ({"done": ["文本"], "blocked": ["文本"]}, "default", None),
        ]
        for data, scope, override in variants:
            with self.subTest(data=data, scope=scope, override=override), self.assertRaises((ValueError, TypeError)):
                r.structured_progress_report(facts=data, scope=scope, override_order=override)
        self.assertFalse(r.ctx.llm.calls)
        self.assertEqual(r._progress_preferences, {"version": 0, "rules": {}})


if __name__ == "__main__":
    unittest.main(verbosity=2)
