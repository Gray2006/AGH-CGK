"""Bounded learning of dialogue choices. All generated instructions are fixed here.

Observed words never become part of a system prompt. Short-lived context and
attribution are separate from the durable, reversible preference state.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

from ..adapters.agh_adapter import BudgetExceeded, BudgetVector
from ..leases.lease import LeaseDenied
from ..ledger_adapter import PurposeCapExceeded
from ..retrieval.injection import wrap_untrusted
from .emotion import Appraisal

# The alternatives describe communicative goals, not sentence templates.
_MOVES = {
    "listen": {
        "detail": "接住对方提到的一个具体细节，别急着给建议。",
        "space": "给对方留出说话的空间，简短回应，不追问、不安排任务。",
        "tension": "若有两种感受同时出现，允许它们并存，不替对方下定义。",
    },
    "help": {
        "next": "直接给一个能验证的下一步，说明怎么看结果。",
        "cause": "从症结切入，区分已经知道的和仍需验证的。",
        "example": "用贴合这个问题的具体例子解释，避开抽象清单。",
    },
    "good_news": {
        "progress": "点出具体进展，语气轻快，别夸大。",
        "relief": "如果前面确实遇到阻碍，回应转折带来的轻松。",
    },
    "talk": {
        "answer": "先回应最想知道的部分，没必要时就到此为止。",
        "angle": "从对方在意的细节切入，补一个有用的新角度。",
    },
}
_MEANINGS = ("焦虑", "紧张", "难过", "委屈", "生气", "孤独", "好累", "开心", "想倾诉", "想要建议")
_ALIAS = re.compile(
    r'我(?:平时|以后)?说(?:的)?\s*[「“"]?([\u4e00-\u9fffA-Za-z]{2,10}?)[」”"]?\s*[，,]?\s*'
    r"(?:其实|就|指的)?(?:是|指|代表)(?:说|我|很|有点|想表达)*(" + "|".join(_MEANINGS) + r")(?=$|[了，。！,.\s])"
)
_LISTEN = re.compile(r"只想(?:说|聊|吐槽|倾诉)|听我说|别(?:急着)?给(?:我)?建议|不想听(?:建议|道理)|想倾诉")
_HELP = re.compile(r"怎么(?:办|做|改|解决|处理|修)|帮我|给我.{0,6}(?:建议|方案)|想要建议|如何|为什么|排查")
_CORRECTION = re.compile(
    r"你(?:又|总是|老是|每次都).{0,10}(?:重复|套话|反问|问我|一样)|你理解错了|你没听懂|别再重复|太像客服"
)
_PRAISE = re.compile(r"^(?:这次|这样|刚才那样)(?:说|回答|解释)?(?:就)?(?:对了|很好|挺好|很自然|很清楚)[！!。~]*$")


def reaction(text: str) -> str | None:
    if _CORRECTION.search(text):
        return "corrected"
    if _PRAISE.fullmatch(text.strip()):
        return "liked"
    return None


def mode_for(text: str, appraisal: Appraisal) -> str:
    # Explicit later requests override an earlier instruction in the same turn.
    # An earlier "只想吐槽" does not override "现在帮我想办法".
    listen = list(_LISTEN.finditer(text))
    help_ = list(_HELP.finditer(text))
    if listen or help_:
        return "help" if help_ and (not listen or help_[-1].start() > listen[-1].start()) else "listen"
    if appraisal.goal_congruence < 0.35:
        return "listen"
    if appraisal.goal_congruence > 0.65:
        return "good_news"
    return "talk"


@dataclass
class Preferences:
    length: str = "normal"
    followups: bool = True
    direct: bool = False
    aliases: dict[str, str] = field(default_factory=dict)
    scores: dict[str, int] = field(default_factory=dict)
    register: int = 0

    def valid(self) -> bool:
        return (
            self.length in ("short", "normal", "full")
            and type(self.followups) is bool
            and type(self.direct) is bool
            and type(self.register) is int
            and -4 <= self.register <= 4
            and len(self.aliases) <= 24
            and all(re.fullmatch(r"[\u4e00-\u9fffA-Za-z]{2,10}", k) and v in _MEANINGS for k, v in self.aliases.items())
            and all(
                k in {f"{m}.{s}" for m, moves in _MOVES.items() for s in moves} and type(v) is int and -4 <= v <= 4
                for k, v in self.scores.items()
            )
        )

    def observe(self, text: str, *, note: bool = False) -> None:
        # A one-off instruction ("这次简短点") must not change future turns.
        if note or re.search(r"以后|之后都|下次|我喜欢你|我希望你|我更喜欢|别总|不要总|别每次", text):
            if re.search(r"(?:别|不要|不用|不必|不喜欢)(?:再|太|过于)?(?:简短|简洁|简明)", text) or (
                re.search(r"太短|展开|详细|多讲|too short", text)
                and not re.search(r"(?:别|不要|不用|不必)(?:再|太|过于)?(?:详细|展开|多讲)", text)
            ):
                self.length = "full"
            elif re.search(r"太长|简短|简洁|简明|短一点|少说|别.{0,2}啰嗦|shorter", text):
                self.length = "short"
            if re.search(r"别|不要|不用|不喜欢|总是|老是|每次都", text) and re.search(
                r"反问|追问|问我|问句|问号", text
            ):
                self.followups = False
            elif re.search(r"可以(?:再)?(?:反问|追问)|多问我", text):
                self.followups = True
            if re.search(r"(?:别|不要|不用|不必|不喜欢)(?:再|太|过于)?直接|温柔|柔和|多安慰", text):
                self.direct = False
            elif re.search(r"直接|套话|客服|别安慰|别.{0,3}客套", text):
                self.direct = True
        if not note and len(text) < 100:
            if re.search(r"哈哈|[啊呀嘛呗啦哦哎唉嘿][，。？！~！\s]*$|咱们|咋办|咋样", text):
                self.register = min(4, self.register + 1)
            elif re.search(r"烦请|请您|劳烦|敬请|请说明|请提供", text):
                self.register = max(-4, self.register - 1)
        if match := _ALIAS.search(text):
            token, meaning = match.groups()
            if token not in _MEANINGS:
                self.aliases[token] = meaning
                if len(self.aliases) > 24:
                    del self.aliases[next(iter(self.aliases))]

    def interpret(self, text: str) -> str:
        if _ALIAS.search(text):
            return text
        if not self.aliases:
            return text
        pattern = "|".join(map(re.escape, sorted(self.aliases, key=len, reverse=True)))

        def replace(match: re.Match[str]) -> str:
            # Personal affect aliases apply to the speaker, not a device/object.
            if match[0] == "没电" and re.search(
                r"手机|电脑|电池|充电|遥控器|耳机|平板|设备|遥控", text[max(0, match.start() - 12) : match.end() + 8]
            ):
                return match[0]
            if match[0].isascii() and (
                (match.start() > 0 and text[match.start() - 1].isascii() and text[match.start() - 1].isalnum())
                or (match.end() < len(text) and text[match.end()].isascii() and text[match.end()].isalnum())
            ):
                return match[0]
            return self.aliases[match[0]]

        return re.sub(pattern, replace, text)

    def adjust(self, move: str, delta: int) -> None:
        if move and delta:
            self.scores[move] = min(4, max(-4, self.scores.get(move, 0) + delta))

    def choose(self, mode: str, recent: list[str]) -> str:
        # A liked strategy can recur, but not on two consecutive turns.
        options = [f"{mode}.{m}" for m in _MOVES[mode]]
        available = [m for m in options if m not in recent[-1:]]
        return max(available, key=lambda m: self.scores.get(m, 0) - recent[-3:].count(m))

    def guidance(self, move: str, *, style: str) -> str:
        mode, action = move.split(".")
        parts = [_MOVES[mode][action]]
        if style in ("short", "concise") or self.length == "short":
            parts.append("尽量一两句，保留关键条件。")
        elif self.length == "full":
            parts.append("把原因和例子讲清楚。")
        if self.register >= 3:
            parts.append("用轻松的日常口语，不刻意模仿对方的口头禅。")
        elif self.register <= -3:
            parts.append("用克制、礼貌的书面表达。")
        if not self.followups:
            parts.append("不要在结尾追问。")
        if self.direct:
            parts.append("直接说内容，省去安慰式开场。")
        return "".join(parts)


@dataclass
class DialogueMemory:
    prefs: Preferences = field(default_factory=Preferences)
    version: int = 0
    checkpoints: list[dict[str, Any]] = field(default_factory=list, repr=False)
    moves: dict[str, str] = field(default_factory=dict)
    rated: dict[str, str] = field(default_factory=dict)
    history: list[tuple[str, str]] = field(default_factory=list, repr=False)

    def remember(self, rid: str, move: str, query: str, reply: str, *, retain: bool) -> None:
        self.moves[rid] = move
        if len(self.moves) > 64:
            del self.moves[next(iter(self.moves))]
        if retain:
            self.history = [*self.history[-2:], (query[:180], reply[:240])]

    def prompt(self, query: str, references: list[dict[str, str]]) -> str:
        context: dict[str, Any] = {}
        if self.history:
            context["近期对话（用户、回复）"] = self.history
        if references:
            context["词义参考"] = references
        if not context:
            return query
        data = json.dumps(context, ensure_ascii=False).replace("<", r"\u003c").replace(">", r"\u003e")
        return query + "\n" + wrap_untrusted(data, source="dialogue")

    def export(self) -> dict[str, Any]:
        return {
            "prefs": asdict(self.prefs),
            "version": self.version,
            "checkpoints": self.checkpoints,
            "moves": self.moves,
            "rated": self.rated,
        }

    @classmethod
    def restore(cls, raw: dict[str, Any]) -> DialogueMemory:
        memory = cls(
            prefs=Preferences(**raw.get("prefs", {})),
            version=int(raw.get("version", 0)),
            checkpoints=raw.get("checkpoints", [])[-5:],
            moves=dict(raw.get("moves", {})),
            rated=dict(raw.get("rated", {})),
        )
        if len(memory.moves) > 64 or len(memory.rated) > 128 or memory.version < 0:
            raise ValueError("invalid dialogue history")
        if not memory.prefs.valid() or any(not Preferences(**c["prefs"]).valid() for c in memory.checkpoints):
            raise ValueError("invalid dialogue preferences")
        return memory


def authorize_change(ctx: Any, *, key: str, before: str, after: str, version: int, reason: str, rid: str) -> bool:
    """Authorize a verified preference snapshot and commit its audit record before publishing it."""
    approver = "system:cgk-verifier"
    decision = ctx.governance.decide(
        scope="prompt",
        applicant=ctx.agent_id,
        approver=approver,
        checks_passed=True,
        user_facing=True,
        change_paths=["dialogue/preferences"],
        change_size=1,
    )

    def emit(kind: str, payload: dict[str, Any]) -> None:
        ctx.emit(kind, payload, purpose="update", idempotency_key=f"{kind}:{key}")

    if not decision["allowed"]:
        emit(
            "boundary.violated",
            {
                "rule_id": "dialogue_update",
                "severity": "high",
                "detail_redacted": decision.get("reason", "denied"),
                "action": "rejected",
            },
        )
        return False
    cost = BudgetVector(compute_units=1, wall_ms=2)
    try:
        reservation = ctx.adapter.reserve(
            purpose="update",
            principal="cgk/agent",
            operation="dialogue_preferences",
            estimate=cost,
            max_tokens=1,
            idempotency_key=key,
            session_id=ctx.session_id,
        )
    except (PurposeCapExceeded, BudgetExceeded):
        emit(
            "budget.exceeded",
            {
                "purpose": "update",
                "lease_id": "",
                "requested": cost.model_dump(),
                "available": ctx.adapter.purpose_available("update").model_dump(),
                "violation": "cap",
                "action": "halted",
            },
        )
        return False
    lease = None
    try:
        lease = ctx.leases.request(
            lease_id=key,
            agent_id=ctx.agent_id,
            scope="prompt",
            candidate_ref=after,
            max_change={"max_artifacts": 1, "max_diff_lines": 1},
            rollback_point=before,
            approver=approver,
            tier=decision["tier"],
            ttl_ms=5000,
        )
        emit("update_lease.granted", lease.to_granted_payload(ctx.clock))
        ctx.leases.validate_for_use(
            key, agent_id=ctx.agent_id, scope="prompt", candidate_ref=after, change={"artifacts": 1, "diff_lines": 1}
        )
    except LeaseDenied as exc:
        ctx.adapter.release(reservation)
        if lease:
            ctx.leases.settle(key, "rejected")
            emit("update_lease.settled", {"lease_id": key, "outcome": "rejected", "change_hash": after})
        emit(
            "boundary.violated",
            {"rule_id": "update_lease", "severity": "high", "detail_redacted": exc.code, "action": "rejected"},
        )
        return False
    ctx.adapter.settle(reservation, cost, idempotency_key=key, session_id=ctx.session_id)
    emit(
        "dialogue.adapted",
        {
            "response_id": rid,
            "reason": reason,
            "version": version,
            "before": before,
            "after": after,
            "tier": decision["tier"],
            "lease_id": key,
            "budget_lease": reservation.public_id,
        },
    )
    ctx.leases.settle(key, "applied")
    emit("update_lease.settled", {"lease_id": key, "outcome": "applied", "change_hash": after})
    return True
