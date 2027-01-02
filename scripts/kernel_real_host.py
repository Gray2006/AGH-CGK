"""Real, loopback-only CGKContext + optional scheduler integration smoke."""

import argparse
import json
import tempfile
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, Request, build_opener

from agh_cgk.adapters.llm_real.client import RealLLM
from agh_cgk.adapters.llm_real.config import ProviderConfig
from agh_cgk.cognitive.kernel import CognitiveKernel
from agh_cgk.cognitive.lexicon import Sense
from agh_cgk.loop import CGKContext
from agh_cgk.runtime.budget import LeaseConflict
from agh_cgk.runtime.capacity import Capacity
from agh_cgk.runtime.execution import Receipt
from agh_cgk.runtime.routing import Route
from agh_cgk.runtime.scheduler import Candidate


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, required=True)
    p.add_argument("--output", type=Path, required=True)
    args = p.parse_args()
    endpoint = f"http://127.0.0.1:{args.port}/v1"
    seen = []
    opener = build_opener(ProxyHandler({}))

    def transport(url, headers, body, timeout):
        assert url == endpoint + "/chat/completions" and urlsplit(url).hostname == "127.0.0.1"
        body = {**body, "seed": 42}
        # no external API key; the trusted local server is launched separately
        req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        with opener.open(req, timeout=timeout) as response:
            if response.geturl() != url:
                raise RuntimeError("unexpected redirect")
            answer = json.load(response)
            seen.append(answer)
            return response.status, answer

    provider = RealLLM(
        ProviderConfig(
            "ollama",
            "openai-completions",
            endpoint,
            "UNUSED",
            "qwen-local",
            timeout_s=120.0,
            temperature_supported=True,
        ),
        api_key="local-only",
        transport=transport,
        max_retries=0,
    )
    ctx = CGKContext(llm=provider)
    with tempfile.TemporaryDirectory() as d:
        k = CognitiveKernel(
            Path(d) / "kernel.sqlite",
            principal="fixture",
            scope="private",
            total_tokens=1000,
            foreground_tokens=100,
            slots=3,
            capacity=Capacity(memory_bytes=100, local_slots=3),
            protected=Capacity(),
            module_demands={
                n: Capacity(memory_bytes=10) for n in ("lexicon", "affect", "world", "planner", "experience")
            },
        )
        k.record_word(
            Sense("e", "private", "fixture", "纸帆", "term", "检查材料", ("工作",), "confirmation", 1, 1, True),
            authorized=True,
        )
        word = k.word("纸帆", ("工作",), effective_ms=2, known_ms=2, authorized=True)
        assert word.meaning == "检查材料" and len(seen) == 0

        def call(_):
            return ctx.call_llm(
                "请用一句简短中文回复：我终于完成了工作。",
                idempotency_key="real-local-1",
                max_tokens=32,
                temperature=0.0,
            )

        def verify(result):
            if len(seen) != 1:
                return None
            response = seen[0]
            usage = response.get("usage")
            if not isinstance(usage, dict):
                return None
            a, b, total = (usage.get(i) for i in ("prompt_tokens", "completion_tokens", "total_tokens"))
            if (
                any(type(v) is not int or v < 0 for v in (a, b, total))
                or total != a + b
                or result["tokens_in"] != a
                or result["tokens_out"] != b
            ):
                return None
            rid = response.get("id")
            if not isinstance(rid, str) or not rid:
                return None
            return Receipt(total, rid)

        route = Candidate(Route("real-host", 1, 512, 120000, 0, True, True), Capacity(local_slots=1), (), call, verify)
        result = k.scheduler.run("host-op", (route,), quality=0, budget=1000, deadline_ms=120000)
        assert result.result["text"] and result.state == "settled"
        assert k.budget.audit()[0] == seen[0]["usage"]["total_tokens"]
        try:
            k.scheduler.run("host-op", (route,), quality=0, budget=1000, deadline_ms=120000)
            raise AssertionError("unexpected repeat")
        except LeaseConflict:
            pass
        assert len(seen) == 1
        report = {
            "provider": "llama.cpp local Qwen",
            "actual_calls": len(seen),
            "word": word.text,
            "word_model_calls": word.model_calls,
            "model_reply": result.result["text"],
            "actual_model_usage": seen[0]["usage"],
            "actual_receipt": seen[0]["id"],
            "ledger": k.budget.snapshot(),
            "replay_refused": True,
            "quality_verified": False,
        }
        args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
