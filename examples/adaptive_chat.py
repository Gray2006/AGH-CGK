"""Offline walkthrough by default. Use --chat to explicitly connect a configured LLM."""

from __future__ import annotations

import argparse
import os

from agh_cgk.adapters.agh_adapter import BudgetExceeded, BudgetVector
from agh_cgk.adapters.llm import RuleLLM
from agh_cgk.adapters.llm_real import LLMError, RealLLM
from agh_cgk.events.clock import FakeClock
from agh_cgk.ledger_adapter import PurposeCapExceeded
from agh_cgk.loop import CGKContext
from agh_cgk.relation import RelationLayer
from agh_cgk.retrieval.real_sources.web_lookup import WebSearchLookup
from agh_cgk.user_relation.generation import DialogueGenerationPolicy


def walkthrough() -> None:
    turns = {
        "我说的「没电」就是好累。": "你说没电的时候，我会按累了来理解。",
        "今天又没电了，只想说两句。": "我理解你的感受。你说，我听着。你看这样行不行？",
        "我分不清自己是委屈还是难过。": "也许两种都有。委屈里往往还夹着一点不公平的感觉。",
        "以后直接点，别总反问我。": "好，我会省掉多余的追问。",
    }
    print("离线演示，模型草稿预先给定。")
    ctx = CGKContext(
        clock=FakeClock(), llm=RuleLLM(turns), budget=BudgetVector(compute_units=10000, wall_ms=60000, usd=10)
    )
    chat = RelationLayer(ctx)
    for message in turns:
        out = chat.converse(user_message=message)
        print(f"\n用户　{message}")
        for item in out["curiosity_questions"]:
            print("内部查阅　", item["question"], item["status"])
        print(f"回复　{out['text']}  [{out['strategy']}]")
    print("\n允许追问", chat.dialogue.prefs.followups)
    print("撤销最近一次偏好更新", chat.rollback_learning())
    print("允许追问", chat.dialogue.prefs.followups)
    print("签名验证", ctx.store.verify())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-updates", action="store_true", help="启动时检测正式版本，但不安装")
    parser.add_argument("--chat", action="store_true", help="使用已配置的模型")
    parser.add_argument("--state", help="个人偏好文件，省略则不落盘")
    parser.add_argument("--wiki", action="append", default=[], metavar="TERM", help="允许查询的公开词条，可重复")
    parser.add_argument("--single-pass", action="store_true", help="禁止额外一次模型改写")
    parser.add_argument("--focused-context", action="store_true", help="小模型可选：短提示、当前消息优先")
    parser.add_argument(
        "--generation-policy",
        choices=("default", "economy", "adaptive"),
        default="default",
        help="可选：低负担提示/修订额度，或额外启用兼容模型的任务级温度",
    )
    parser.add_argument("--units", type=int, default=50000, help="本进程计算预算")
    args = parser.parse_args()
    if args.check_updates:
        from agh_cgk.update import UpdateError, check_for_updates

        try:
            update = check_for_updates()
            if update.status == "available":
                print(f"发现 CGK 新版 {update.latest}：{update.url}（不会自动安装）")
            else:
                print(f"CGK 版本状态：{update.status}，正式版 {update.latest}")
        except UpdateError:
            print("无法检查 CGK 更新，仍可继续使用本地版本。")
    if not args.chat:
        walkthrough()
        return
    if os.environ.get("CGK_REAL_LLM") != "1":
        parser.error("请先配置模型，并显式设置 CGK_REAL_LLM=1")
    ctx = CGKContext(llm=RealLLM.from_env(), budget=BudgetVector(compute_units=args.units, wall_ms=300000, usd=10))
    policy = (
        None
        if args.generation_policy == "default"
        else DialogueGenerationPolicy(sampling_enabled=(args.generation_policy == "adaptive"))
    )
    chat = RelationLayer(ctx, focused_context=args.focused_context, generation_policy=policy)
    if args.state:
        chat.load_state(args.state)
    if args.wiki:
        chat.curiosity.lookup = WebSearchLookup(allowed_terms=frozenset(args.wiki))
    print("输入 /like、/dislike 加可选说明，/undo 撤销一次学习，/quit 退出。")
    rid = None
    while True:
        try:
            message = input("你 > ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if message == "/quit":
            break
        if not message:
            continue
        command, _, note = message.partition(" ")
        try:
            if command == "/undo":
                print("已撤销" if chat.rollback_learning() else "没有可撤销的更新，或更新未获授权")
            elif command in ("/like", "/dislike"):
                if rid:
                    result = chat.feedback(rid, "liked" if command == "/like" else "disliked", note=note)
                    print(
                        "未重复更新" if result.get("duplicate") else "未获授权" if result.get("skipped") else "已记录"
                    )
            else:
                out = chat.converse(user_message=message, retry_repetition=not args.single_pass)
                rid = out["response_id"]
                print("AI >", out["text"])
                for item in out["references"]:
                    print("参考", item["term"], item["source_uri"], item["license"])
            if args.state:
                chat.persist_state(args.state)
        except (BudgetExceeded, PurposeCapExceeded):
            print("本次会话预算不足，已停止。")
            break
        except LLMError as exc:
            print("调用模型失败，请检查服务配置和连接。", exc.status)


if __name__ == "__main__":
    main()
