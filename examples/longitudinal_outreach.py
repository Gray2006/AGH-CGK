"""Paired synthetic timeline. Use a fresh process for each source tree."""

import argparse
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory

from agh_cgk.adapters.llm_real.client import RealLLM
from agh_cgk.cognition import DAY, HOUR, AutonomyPolicy
from agh_cgk.events.clock import FakeClock
from agh_cgk.loop import BudgetVector, CGKContext
from agh_cgk.relation import RelationLayer
from autonomous_agent import make_kernel
from long_term_eval import LargerLocalModel

# Day, host-confirmed event, phase, synthetic rating, two live turns and a memory probe.
SESSIONS = (
    (
        0,
        "interview",
        "upcoming",
        "liked",
        "我想到面试就很紧张，尤其是自我介绍。",
        "我想先说说担心的地方，先别给建议。",
        "面试",
    ),
    (2, "meeting", "recent", "liked", "我准备面试的时候又很紧张。", "我想要一句能自然开场的话。", "面试"),
    (5, "project", "open", "liked", "我对项目评审很紧张，担心被否定。", "我只想缓一会儿。", "项目"),
    (9, "interview", "milestone", "accepted", "我面试结束了，终于松了口气。", "说完最后一句才发现手心全是汗。", "面试"),
    (
        14,
        "presentation",
        "upcoming",
        "disliked",
        "我想到演讲就很紧张，怕忘词。",
        "给我一个忘词时能用的过渡句。",
        "演讲",
    ),
    (19, "project", "open", "disliked", "我想到项目进度就很紧张。", "这次只听我说就好。", "项目"),
    (26, "interview", "recent", "disliked", "我想到下一次面试又很紧张。", "我最怕突然被问到空白期。", "面试"),
    (60, "meeting", "recent", "ignored", "我准备演讲时很开心。", "我能慢慢享受站在台上的感觉了。", "面试"),
)


class FlashProbe:
    """Explicit official-only route. Never reuse arbitrary endpoint overrides."""

    def __init__(self):
        self.client = RealLLM.from_env(
            {
                "CGK_LLM_BACKEND": "deepseek",
                "CGK_LLM_MODEL": "deepseek-flash",
                "CGK_DEEPSEEK_THINKING": "disabled",
                "CGK_LLM_MAX_RETRIES": "0",
                "DEEPSEEK_API_KEY": os.environ.get("DEEPSEEK_API_KEY", ""),
            }
        )
        self.calls = self.total_in = self.total_out = 0
        self.last_text = ""
        self.failed = False

    def complete(self, prompt, *, system=None, max_tokens=48):
        if self.calls >= 48 or self.failed:
            self.failed = True
            raise RuntimeError("Flash probe stopped")
        self.failed = True
        self.last_text = self.client.complete(prompt, system=system, max_tokens=max_tokens, temperature=0)
        usage = self.last_usage()
        self.calls += 1
        self.total_in += usage.tokens_in
        self.total_out += usage.tokens_out
        if not self.last_text.strip():
            raise ValueError("missing final response")
        self.failed = False
        return self.last_text

    def last_usage(self):
        return self.client.last_usage()


def evaluate(model, directory, candidate, *, sessions=SESSIONS):
    path = str(Path(directory) / "profile.json")
    policy = AutonomyPolicy(
        enabled=True,
        outreach_enabled=True,
        contextual_outreach=True,
        research_daily=0,
        **({"conversational_outreach": True} if candidate else {}),
    )
    for session, (day, key, phase, signal, first, second, topic) in enumerate(sessions, 1):
        clock = FakeClock((20000 + day) * DAY + 12 * HOUR)
        ctx = CGKContext(clock=clock, llm=model, budget=BudgetVector(compute_units=1000000, wall_ms=3600000, usd=1))
        sent = []
        kernel = make_kernel(directory, policy=policy, send=lambda key, body, sent=sent: sent.append(body) or True)
        chat = RelationLayer(
            ctx, focused_context=True, cognitive_kernel=kernel, **({"longitudinal_feedback": True} if candidate else {})
        )
        if session > 1:
            chat.load_state(path)
        for turn, query in enumerate((first, second, f"你还记得我之前谈到{topic}时的心情吗？", None), 1):
            before = model.calls, model.total_in, model.total_out
            row = {"session": session, "day": day, "turn": turn, "query": query}
            if query:
                result = chat.converse(user_message=query, max_tokens=48, learn_unknown=False)
                row.update(
                    reply=result["text"],
                    warnings=result.get("expression_warnings", []),
                    plan=result.get("expression_plan"),
                    reference=result.get("emotional_memory_reference"),
                )
                if turn == 1:
                    response = chat.feedback(result["response_id"], signal)
                    row["credited"] = result["response_id"] in chat.dialogue.rated and not response.get("skipped")
                    row["base_scores"] = dict(chat.dialogue.prefs.expression_scores)
                    if candidate:
                        row["rolling_scores"] = chat.expression_evaluation()["rolling_expression_scores"]
                    row["synthetic_feedback"] = signal
            else:
                kernel.note_recent_event(ctx, category=key, phase=phase)
                clock.advance(4 * HOUR)
                tick = kernel.tick(ctx)
                row.update(
                    event=key,
                    status=tick["status"],
                    reply=sent[0] if sent else "",
                    draft=model.last_text if model.calls > before[0] else "",
                )
            if isinstance(model, FlashProbe) and model.failed:
                raise RuntimeError("incomplete Flash trial")
            row.update(
                calls=model.calls - before[0],
                input_tokens=model.total_in - before[1],
                output_tokens=model.total_out - before[2],
            )
            print(json.dumps(row, ensure_ascii=False), flush=True)
        chat.persist_state(path)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", help="GGUF file or deepseek-flash (paid official API)")
    parser.add_argument("--candidate", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        model = FlashProbe() if args.model == "deepseek-flash" else LargerLocalModel(args.model, 6)
        evaluate(model, directory, args.candidate)
