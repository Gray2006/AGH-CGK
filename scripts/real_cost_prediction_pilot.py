"""Actual held-out provider-cost prediction from a frozen historic receipt set."""

import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.runtime.adaptive import AdaptiveScheduler
from agh_cgk.runtime.budget import BudgetLedger
from agh_cgk.runtime.capacity import Capacity, CapacityPool
from agh_cgk.runtime.estimate import Cost, DurableCostHistory, Workload
from agh_cgk.runtime.execution import Receipt
from agh_cgk.runtime.modules import ModuleRegistry
from agh_cgk.runtime.routing import Route
from agh_cgk.runtime.scheduler import Candidate, Scheduler


def digest(obj):
    return hashlib.sha256(
        json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    ).hexdigest()


def verify(data):
    usage = data["usage"]
    assert data["model"] == "qwen-local"
    assert all(type(usage[k]) is int and usage[k] >= 0 for k in ("prompt_tokens", "completion_tokens", "total_tokens"))
    assert usage["prompt_tokens"] + usage["completion_tokens"] == usage["total_tokens"]
    return Receipt(usage["total_tokens"], data["id"])


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--calibration", type=Path, required=True)
    args = parser.parse_args()
    root = args.output
    root.mkdir(parents=True, exist_ok=True)
    if (root / "manifest.json").exists():
        raise RuntimeError("preserve frozen actual test")
    workload = Workload("Qwen2.5-1.5B-Q4_K_M", "typed-personal-lexicon", False, "llama-b5400")
    ledger = BudgetLedger(root / "budget.sqlite", total=10000, foreground=0, slots=2)
    history = DurableCostHistory(ledger, window=24, minimum_samples=20)
    train = json.loads((args.calibration / "pairs.json").read_text())
    seen = set()
    records = []
    # A separate research ledger imports previously observed actual receipts.
    # This is reconstruction, not a newly executed provider invocation.
    for row in train:
        case = row["baseline"]["case"]
        c = row["case"]["id"]
        data = json.loads((args.calibration / f"{c}-baseline.json").read_text())
        receipt = verify(data)
        assert (
            receipt.receipt_id == row["baseline"]["receipt"]
            and receipt.total_tokens == row["baseline"]["accounted_tokens"]
        )
        assert receipt.receipt_id not in seen
        seen.add(receipt.receipt_id)
        op = f"historic-{c}"
        ledger.reserve(op, case["token_cap"])
        ledger.dispatch(op)
        ledger.settle(op, receipt.total_tokens, receipt=receipt.receipt_id)
        history.record(workload, op, row["baseline"]["latency_ms"], verified=True)
        records.append(
            {
                "case": c,
                "receipt": receipt.receipt_id,
                "tokens": receipt.total_tokens,
                "latency_ms": row["baseline"]["latency_ms"],
                "input_digest": case["input_digest"],
            }
        )
    assert len(records) == 24
    forecast, count = history.estimate(workload, floor=Cost(0, 0))
    assert count == 24
    fixtures = [
        ("秋灯", "更新笔记"),
        ("青竹", "先核对材料"),
        ("雨舟", "等待同伴"),
        ("石页", None),
        ("蓝桥", "重新检查文件"),
        ("月窗", None),
    ]
    prompts = []
    for i, (word, meaning) in enumerate(fixtures):
        system = "根据确切本人用语记录回答，简短，不确定就说不确定，不猜。"
        system += f"本人确认：{word}指{meaning}。" if meaning else "本人用语没有可用的唯一含义记录。"
        query = f"我说{word}是什么意思？"
        body = {
            "model": "qwen-local",
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": query}],
            "temperature": 0,
            "seed": 42,
            "max_tokens": 24,
        }
        prompts.append(
            {
                "id": f"new-{i}",
                "word": word,
                "expected": meaning or "不确定",
                "body": body,
                "input_digest": digest(body),
            }
        )
    assert len({x["input_digest"] for x in prompts}) == 6
    manifest = {
        "historic_receipts": records,
        "frozen_prediction": {"tokens": forecast.tokens, "latency_ms": forecast.latency_ms},
        "heldout": prompts,
        "model": "Qwen2.5-1.5B-Instruct-Q4_K_M",
        "hard_token_cap": 256,
        "deadline_ms": 120000,
        "ongoing_training": False,
        "production_quality_gate": False,
    }
    (root / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2))
    pool = CapacityPool(Capacity(local_slots=1))
    adaptive = AdaptiveScheduler(Scheduler(ledger, pool, ModuleRegistry(pool)), history)
    opener = build_opener(ProxyHandler({}))
    url = f"http://127.0.0.1:{args.port}/v1/chat/completions"

    def call(body):
        req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=120) as response:
            if response.geturl() != url:
                raise RuntimeError("unexpected redirect")
            return json.load(response)

    warm = call(
        {
            "model": "qwen-local",
            "messages": [{"role": "user", "content": "你好。"}],
            "temperature": 0,
            "seed": 42,
            "max_tokens": 8,
        }
    )
    (root / "warmup.json").write_text(json.dumps(warm, ensure_ascii=False, indent=2))
    results = []
    for case in prompts:
        # Only the research model arm; this does not deploy or promote the
        # weak quality baseline from the earlier matched vocabulary study.
        route = Route("model", 1, 256, 120000, 0, True, True)
        candidate = Candidate(route, Capacity(local_slots=1), (), lambda _, body=case["body"]: call(body), verify)
        result = adaptive.run(
            case["id"],
            (candidate,),
            {"model": workload},
            {"model": Cost(0, 0)},
            quality=0,
            budget=256,
            deadline_ms=120000,
            authorized_learning=False,
        )
        assert result.result.state == "settled"
        data = result.result.result
        receipt = verify(data)
        assert receipt.receipt_id not in seen
        seen.add(receipt.receipt_id)
        pred = result.predictions[0].expected
        assert pred == forecast and result.predictions[0].sample_count == 24
        text = data["choices"][0]["message"]["content"]
        row = {
            "case": case["id"],
            "receipt": receipt.receipt_id,
            "tokens": receipt.total_tokens,
            "predicted": pred.tokens,
            "predicted_latency_ms": pred.latency_ms,
            "scheduler_latency_ms": result.scheduler_elapsed_ms,
            "wrapper_latency_ms": result.total_elapsed_ms,
            "text": text,
            "strict_pass": case["expected"] in text,
            "within_token_estimate": receipt.total_tokens <= pred.tokens,
            "within_latency_estimate": result.scheduler_elapsed_ms <= pred.latency_ms,
            "hard_bound": ledger.read_lease(case["id"]).reserved,
            "observation": result.observation,
        }
        assert row["hard_bound"] == 256
        results.append(row)
        (root / f"{case['id']}.provider.json").write_text(json.dumps(data, ensure_ascii=False, indent=2))
        (root / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2))
        print(row, flush=True)
    report = {
        "historic_calibration": 24,
        "fresh_calls": len(results),
        "token_coverage": sum(r["within_token_estimate"] for r in results),
        "latency_coverage": sum(r["within_latency_estimate"] for r in results),
        "actual_tokens": sum(r["tokens"] for r in results),
        "predicted_tokens": forecast.tokens,
        "predicted_latency_ms": forecast.latency_ms,
        "calibration_unchanged": history.estimate(workload, floor=Cost(0, 0)) == (forecast, 24),
        "hard_cap_unchanged": True,
        "ledger_actual": ledger.audit(),
        "promoted": False,
    }
    (root / "report.json").write_text(json.dumps(report, indent=2))
    print(report)


if __name__ == "__main__":
    main()
