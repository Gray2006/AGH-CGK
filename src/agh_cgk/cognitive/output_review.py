"""Opt-in zero-generation repair of narrow, detectable output defects.

Never adds a sentence or user emotion. No semantic quality guarantee.
"""

import re
from dataclasses import dataclass

from ..user_relation.grounding import CRITICAL, eligible, issues
from .dialogue import DialogueFrame, check_draft_contract, remove_unconfirmed_agenda
from .draft_guard import DraftEvidence, check_draft_evidence


@dataclass(frozen=True)
class Review:
    text: str
    repairs: tuple[str, ...]
    before_flags: tuple[str, ...]
    after_flags: tuple[str, ...]
    withheld: bool
    model_calls: int = 0


# Long clauses only: preserve interjections, rhetorical repetition and examples.
_EXACT_SPLIT = re.compile(r"([，,。！？!?；;\n]+)")


def _dedup(text):
    parts = _EXACT_SPLIT.split(text)
    result = []
    last = None
    n = 0
    i = 0
    while i < len(parts):
        chunk = parts[i]
        punct = parts[i + 1] if i + 1 < len(parts) else ""
        normalized = chunk.strip()
        if normalized and len(normalized) >= 8 and normalized == last:
            # Preserve the final sentence closure instead of dangling comma.
            if result and punct and punct[-1] in "。！？!?":
                result[-1] = punct
            n += 1
        else:
            result.extend((chunk, punct))
            last = normalized if normalized else None
        i += 2
    return "".join(result), n


def review_without_generation(
    query,
    text,
    frame: DialogueFrame,
    *,
    authorized: bool,
    protected: bool = False,
    no_agenda_supplied: bool = False,
    previous_user_text: str = "",
    critical_gate: bool = False,
    draft_evidence: DraftEvidence | None = None,
):
    # The optional context is already authenticated by the host. It must be
    # prior user evidence, not an assistant assertion or fabricated history.
    if (
        authorized is not True
        or type(protected) is not bool
        or type(no_agenda_supplied) is not bool
        or type(previous_user_text) is not str
        or len(previous_user_text) > 4096
        or type(critical_gate) is not bool
        or type(query) is not str
        or type(text) is not str
        or type(frame) is not DialogueFrame
    ):
        raise PermissionError("explicit host review contract required")
    if draft_evidence is not None and (type(draft_evidence) is not DraftEvidence or not frame.direct_draft):
        raise PermissionError("extra evidence contract only for explicit send-ready draft")

    def contract_ok(value):
        return check_draft_contract(frame, value, authorized=True)["eligible"] and (
            draft_evidence is None or check_draft_evidence(draft_evidence, value, authorized=True)["eligible"]
        )

    before = tuple(sorted(issues(query, text, previous=previous_user_text)))
    if protected or re.search(r"原样|逐字|照抄|重复|翻译|引用|代码|脚本|示例|剧本|台词", query) or "```" in text:
        return Review(text, (), before, before, False)
    strict = critical_gate and frame.mode == "reply" and eligible(query)
    repaired, removed = _dedup(text)
    repairs = ["exact_repeat"] if removed else []
    if no_agenda_supplied and frame.mode == "draft":
        agenda = remove_unconfirmed_agenda(repaired, authorized=True, no_agenda_supplied=True)
        if agenda["removed"]:
            repaired = agenda["text"]
            repairs.append("unsupported_agenda")
    after = tuple(sorted(issues(query, repaired, previous=previous_user_text)))
    original_contract = contract_ok(text)
    changed_contract = contract_ok(repaired)
    if not repaired.strip() or set(after) - set(before) or (original_contract and not changed_contract):
        return Review(
            text,
            (),
            before,
            before,
            not original_contract or "unsupported_agenda" in repairs or (strict and bool(set(before) & CRITICAL)),
        )
    # A host may ask for a strict review of ordinary replies. Existing critical
    # flags then withhold the candidate, without generating replacements or
    # silently modifying protected text. Heuristic false positives remain
    # possible; do not enable this gate by default.
    blocked = strict and bool(set(after) & CRITICAL)
    return Review(repaired, tuple(repairs), before, after, not changed_contract or blocked)
