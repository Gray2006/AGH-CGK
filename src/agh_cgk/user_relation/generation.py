"""Opt-in task-specific decoding and bounded low-overhead optional revision policy.

Temperatures are requests to a compatible adapter, not guarantees of style,
truth or deterministic output. Critical safety/role/fact repairs are never
suppressed by the optional revision budget.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from ..adapters.sampling import validate_temperature

# High precision scope boundary; a date in an emotional report alone is not
# a request for factual generation. Preserve cautious generation for numbers,
# identifiers, explicit practical requests and high-consequence domains.
_GUARDED = re.compile(
    r"\d|地址|金额|价格|日期|编号|密码|账号|身份证|原样|照抄|逐字|代码|函数|命令|公式|会议时间|开会时间|什么时间|什么时候|几点|多少|"
    r"自杀|自残|自伤|不想活|想死|伤害自己|活不下去|急救|急诊|用药|药物|诊断|医疗|法律|合同|"
    r"投资|贷款|转账|紧急|安全事故|"
    r"\b(?:suicide|self-harm|emergency|medication|diagnosis|legal|contract|loan|password|"
    r"account number|address|verbatim|code|function|formula|when is|what time|how much|how many)\b",
    re.I,
)


@dataclass(frozen=True)
class SamplingDecision:
    reason: str
    temperature: float | None


@dataclass(frozen=True)
class DialogueGenerationPolicy:
    """Safe opt-in; defaults of RelationLayer itself remain backward compatible.

    max_optional_share is an observed rolling ratio, not a pre-call cost
    guarantee; existing provider/AGH budgets remain independently enforced.
    """

    sampling_enabled: bool = True
    economy_enabled: bool = True
    expressive_temperature: float = 0.55
    gentle_temperature: float = 0.35
    playful_temperature: float = 0.65
    guarded_temperature: float = 0.1
    revision_temperature: float = 0.2
    optional_window: int = 16
    max_optional_revisions: int = 1
    max_optional_share: float = 0.12
    adaptive_limits: bool = False

    def __post_init__(self):
        if type(self.adaptive_limits) is not bool:
            raise ValueError("adaptive_limits must be boolean")
        if type(self.sampling_enabled) is not bool or type(self.economy_enabled) is not bool:
            raise ValueError("generation switches must be boolean")
        for value in (
            self.expressive_temperature,
            self.gentle_temperature,
            self.playful_temperature,
            self.guarded_temperature,
            self.revision_temperature,
        ):
            if validate_temperature(value) is None:
                raise ValueError("policy temperature cannot be None")
        if type(self.optional_window) is not int or not 4 <= self.optional_window <= 32:
            raise ValueError("optional_window must be 4..32")
        if type(self.max_optional_revisions) is not int or not 0 <= self.max_optional_revisions <= self.optional_window:
            raise ValueError("max_optional_revisions must be 0..optional_window")
        if validate_temperature(self.max_optional_share) is None:
            raise ValueError("max_optional_share cannot be None")
        if self.guarded_temperature > 0.3 or self.revision_temperature > 0.5:
            raise ValueError("guarded/revision temperatures must be <=0.3/0.5")
        if self.gentle_temperature > 0.5:
            raise ValueError("gentle temperature must be <=0.5")

    def simple_greeting(self, query):
        return self.adaptive_limits and bool(
            re.fullmatch(r"(?:你好呀?|嗨|早安|晚安|谢谢你?|hi|hello|thanks)[！!。 .~～]*", query.strip(), re.I)
        )

    def output_limit(self, query, ceiling, *, protected=False, length="normal"):
        """Only shorten explicit or narrowly recognized small talk. Never expand a host cap."""
        if not self.adaptive_limits or protected or length == "full" or type(ceiling) is not int:
            return ceiling
        text = query.strip()
        if self.simple_greeting(text):
            return min(ceiling, 64)
        if len(text) <= 64 and not re.search(r"详细|展开|解释|步骤|代码|分析|列出|逐条|[？?\d]|\n", text):
            if re.match(r"^(?:一句话回答|简短回答|简短回复)[：:，,].+", text):
                return min(ceiling, 128)
            if length == "short" and re.fullmatch(
                r"我(?:今天|现在)?(?:有点|很|挺)?(?:开心|疲惫|累|高兴|紧张|失落)[啦了呀。！!]*", text
            ):
                return min(ceiling, 128)
        return ceiling

    def decide(
        self,
        query: str,
        *,
        move: str,
        scene: str,
        style: str,
        emotional: bool,
        intensive: bool = False,
        preference: bool = False,
        revision: bool = False,
        critical: bool = False,
    ) -> SamplingDecision:
        if not self.sampling_enabled:
            return SamplingDecision("disabled", None)
        if (
            critical
            or style in ("direct", "verbatim")
            or move.startswith("help.")
            or preference
            or _GUARDED.search(query)
        ):
            return SamplingDecision("guarded", self.guarded_temperature)
        if revision:
            return SamplingDecision("revision", self.revision_temperature)
        if not emotional:
            return SamplingDecision("provider_default", None)
        if scene in ("joy", "relief") and style == "playful" and not intensive:
            return SamplingDecision("playful", self.playful_temperature)
        if (
            (intensive and scene not in ("joy", "relief"))
            or style in ("gentle", "listening")
            or scene in ("hurt", "anxiety", "anger", "fatigue", "mixed")
        ):
            return SamplingDecision("gentle", self.gentle_temperature)
        return SamplingDecision("expressive", self.expressive_temperature)

    def optional_allowed(self, rows: list[dict[str, Any]]) -> tuple[bool, str]:
        if not self.economy_enabled:
            return True, "disabled"
        if self.max_optional_share == 0:
            return False, "observed_share_limit"
        window = rows[-self.optional_window :]
        optional = [r for r in window if r.get("retry_kind") == "optional"]
        if len(optional) >= self.max_optional_revisions:
            return False, "count_limit"
        total = sum(r.get("input_tokens", 0) + r.get("output_tokens", 0) for r in window)

        # Legacy profiles lack split revision usage: estimate half of the total
        # only for old optional multi-call records. New records use actual usage.
        def revision_tokens(row: dict[str, Any]) -> int:
            if row.get("revision_input_tokens") is None:
                return (
                    (row.get("input_tokens", 0) + row.get("output_tokens", 0)) // 2
                    if row.get("model_calls", 0) > 1
                    else 0
                )
            return row.get("revision_input_tokens", 0) + row.get("revision_output_tokens", 0)

        overhead = sum(revision_tokens(r) for r in optional)
        if total and overhead / total >= self.max_optional_share and overhead:
            return False, "observed_share_limit"
        return True, "allowed"


def compact_fixed_guidance(*chunks: str) -> str:
    """Remove only exact duplicate nonempty fixed clauses; never truncate content.

    Only called with package-owned guidance, never raw user text, factual
    references, history or arbitrary model-produced text. Preserve order.
    """
    seen = set()
    parts = []
    for chunk in chunks:
        for unit in re.findall(r"[^。！？；]*[。！？；]?|[。！？；]", chunk):
            unit = unit.strip()
            if unit and unit not in seen:
                seen.add(unit)
                parts.append(unit)
    return "".join(parts)
