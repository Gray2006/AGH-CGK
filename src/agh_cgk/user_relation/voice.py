"""Learned voice: phrasing bank + feedback-driven preferences, persisted locally.

Instead of a fixed opening sentence, the AI keeps a weighted bank of short
phrases per function (acknowledge / soften / pivot / close) in Chinese and
English. Each phrase has a weight that grows when users accept a reply and
shrinks when they correct or ignore it (bounded). Selection is weighted and
seeded, and never repeats the most recently used phrase, so wording varies
turn to turn while still learning what this user responds to.

No extra LLM tokens: selection and learning are local arithmetic. Learned state
is exportable/loadable and is not a governance change (never edits caps, gates
or budgets).
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PHRASES: dict[str, dict[str, tuple[str, ...]]] = {
    "acknowledge": {
        "zh": (
            "听着就沉。 ",
            "这确实不好受。 ",
            "卡在这里挺磨人的。 ",
            "确实有点挫败。 ",
            "够呛。 ",
            "这事挺费神的。 ",
        ),
        "en": (
            "That sounds heavy. ",
            "I hear the weight in that. ",
            "That's a lot to sit with. ",
            "Rough one. ",
            "Yeah, that's a hard place to be. ",
        ),
    },
    "soften": {
        "zh": ("不急，", "慢慢来，", "先把这口气缓一下，", "别急着下结论，"),
        "en": ("Take it slow. ", "No rush. ", "Let's not jump to conclusions. "),
    },
    "pivot": {
        "zh": ("说回正事，", "那我说说我的看法，", "我先讲事实，", "换个角度，"),
        "en": ("Back to the point, ", "Here's what I see: ", "Let's look at the facts: "),
    },
    "close": {
        "zh": ("你看这样行不行？", "要不要先试这一小步？", "我说完了，你怎么看？", "需要我接着往下查吗？"),
        "en": ("Does that fit?", "Want to try that small step?", "What do you think?"),
    },
    "self_disclose": {
        "zh": ("我可能漏看了一个细节。", "我对这个判断还没把握。", "说实话这题我也拿不准。"),
        "en": ("I may have missed a detail.", "Honestly, I'm not sure either."),
    },
}


@dataclass
class VoiceProfile:
    """Learnable expression preferences for one user/session."""

    verbosity: float = 0.5  # 0 terse .. 1 fuller
    warmth: float = 0.5  # chance of acknowledgement / self-disclosure
    directness: float = 0.6
    phrase_weights: dict[str, float] = field(default_factory=dict)
    learned_phrases: dict[str, list[str]] = field(default_factory=dict)  # function -> user-seeded phrases
    turns: int = 0
    accepted: int = 0
    corrected: int = 0
    ignored: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "verbosity": round(self.verbosity, 4),
            "warmth": round(self.warmth, 4),
            "directness": round(self.directness, 4),
            "phrase_weights": {k: round(v, 4) for k, v in self.phrase_weights.items()},
            "learned_phrases": {k: list(v) for k, v in self.learned_phrases.items()},
            "turns": self.turns,
            "accepted": self.accepted,
            "corrected": self.corrected,
            "ignored": self.ignored,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> VoiceProfile:
        return cls(
            verbosity=float(data.get("verbosity", 0.5)),
            warmth=float(data.get("warmth", 0.5)),
            directness=float(data.get("directness", 0.6)),
            phrase_weights={str(k): float(v) for k, v in (data.get("phrase_weights") or {}).items()},
            learned_phrases={
                str(k): [str(x) for x in (v or [])] for k, v in (data.get("learned_phrases") or {}).items()
            },
            turns=int(data.get("turns", 0)),
            accepted=int(data.get("accepted", 0)),
            corrected=int(data.get("corrected", 0)),
            ignored=int(data.get("ignored", 0)),
        )

    def valid(self) -> bool:
        return (
            all(0 <= value <= 1 for value in (self.verbosity, self.warmth, self.directness))
            and all(0.05 <= weight <= 5 for weight in self.phrase_weights.values())
            and all(
                len(phrases) <= 24 and all(0 < len(p) <= 12 for p in phrases)
                for phrases in self.learned_phrases.values()
            )
        )

    def weight(self, key: str) -> float:
        return self.phrase_weights.get(key, 1.0)


_COMPOSE_ZH = {
    "concerned": {
        "clauses": (
            "这可真够呛",
            "听着就挺熬人的",
            "一下子确实很难受",
            "心里堵得慌吧",
            "这事儿真够折腾的",
            "真不容易",
            "这也太磨人了",
            "听着都替你累",
            "够呛",
            "这可不好办",
        ),
        "particles": ("", "", "唉，", "", "嗯，"),
        "tags": ("", "", "慢慢来吧", "", "先缓缓", ""),
        "ends": ("。", "。", "。", "！"),
    },
    "serious": {
        "clauses": (
            "我直说了",
            "不绕弯子了",
            "按事实来",
            "把话挑明",
            "摊开说",
            "咱把事说清",
            "说句实在的",
            "我讲重点",
            "咱不兜圈子",
        ),
        "particles": ("", "行，", "嗯，", "得，"),
        "tags": ("", "就这么办", "别绕弯子", "按这个来"),
        "ends": ("。", "。", "。", "！"),
    },
    "warm": {
        "clauses": (
            "这不错",
            "有点意思",
            "这挺稳的",
            "可以啊",
            "挺好啊",
            "这波可以",
            "有点东西",
            "成了",
            "可以可以",
        ),
        "particles": ("", "", "哟，", "诶，", "嗯，", "嘿，", "哈，"),
        "tags": ("", "我记下了", "这思路行", "这波不亏"),
        "ends": ("。", "。", "。", "！"),
    },
}
_COMPOSE_EN = {
    "concerned": {
        "clauses": (
            "that's a rough one",
            "that sounds heavy",
            "that's a lot to carry",
            "that's rough",
            "yeah, that stings",
        ),
        "particles": ("", "Honestly, ", "Look, ", "Yeah, "),
        "tags": ("", "I get why", "take it slow", "no rush"),
    },
    "serious": {
        "clauses": ("let's be straight", "straight up", "let's look at it", "here's the thing", "no sugar-coating"),
        "particles": ("", "Okay, ", "Right, ", "Look, "),
        "tags": ("", "facts first", "stay on it", "no dancing around"),
    },
    "warm": {
        "clauses": ("that works", "I like it", "that's a good one", "that's solid", "that's clean"),
        "particles": ("", "Nice, ", "Ha, ", "Alright, "),
        "tags": ("", "I'll remember that", "that's the move", "good stuff"),
    },
}

_INTENT_CUES: tuple[tuple[str, str], ...] = (
    ("谢谢", "close"),
    ("辛苦了", "close"),
    ("麻烦你", "close"),
    ("烦死", "acknowledge"),
    ("好累", "acknowledge"),
    ("太难", "acknowledge"),
    ("崩溃", "acknowledge"),
    ("委屈", "acknowledge"),
    ("气死", "acknowledge"),
    ("着急", "acknowledge"),
    ("搞定", "close"),
    ("不错", "close"),
    ("可以啊", "close"),
    ("太离谱", "acknowledge"),
    ("受不了", "acknowledge"),
    ("顶不住", "acknowledge"),
    ("无语", "acknowledge"),
    ("受不了了", "acknowledge"),
)


class VoiceLearner:
    """Weighted phrase selection + feedback updates; deterministic with seed."""

    def __init__(
        self,
        *,
        profile: VoiceProfile | None = None,
        phrases: dict[str, dict[str, tuple[str, ...]]] | None = None,
        seed: int | None = None,
    ) -> None:
        self.profile = profile or VoiceProfile()
        self.phrases = phrases or DEFAULT_PHRASES
        self._rng = random.Random(seed) if seed is not None else None
        self._recent: list[str] = []
        self._last_turn = 0
        self._chosen_by_response: dict[str, list[tuple[str, str]]] = {}

    def pick(self, function: str, *, cjk: bool, turn: int, avoid_recent: int = 2) -> str | None:
        lang = "zh" if cjk else "en"
        base = list(self.phrases.get(function, {}).get(lang, ()))
        learned = [p for p in self.profile.learned_phrases.get(function, []) if _cjk(p) == cjk]
        options = [*base, *learned]
        if not options:
            return None
        recent = set(self._recent[-avoid_recent:]) if avoid_recent > 0 else set()
        candidates = [p for p in options if p not in recent] or options
        weights = [max(0.05, self.profile.weight(f"{function}:{lang}:{p}")) for p in candidates]
        if self._rng is not None:
            choice = self._rng.choices(candidates, weights=weights, k=1)[0]
        else:
            digest = hashlib.sha256(f"{function}:{lang}:{turn}".encode()).digest()
            total = sum(weights)
            target = (digest[0] / 255.0) * total
            choice = candidates[-1]
            acc = 0.0
            for cand, w in zip(candidates, weights, strict=False):
                acc += w
                if target <= acc:
                    choice = cand
                    break
        return choice

    def learn_phrase(self, function: str, phrase: str, *, weight: float = 0.9) -> bool:
        """Adopt a short phrase heard from the user (so the AI's vocabulary grows with the dialogue)."""
        phrase = phrase.strip()
        if not (1 <= len(phrase) <= 12):
            return False
        learned = self.profile.learned_phrases.setdefault(function, [])
        if phrase in learned:
            key = f"{function}:{'zh' if _cjk(phrase) else 'en'}:{phrase}"
            self.profile.phrase_weights[key] = min(5.0, self.profile.weight(key) * 1.05)
            return False
        learned.append(phrase)
        if len(learned) > 24:
            old = learned.pop(0)
            self.profile.phrase_weights.pop(f"{function}:{'zh' if _cjk(old) else 'en'}:{old}", None)
        self.profile.phrase_weights[f"{function}:{'zh' if _cjk(phrase) else 'en'}:{phrase}"] = _clamp(weight, 0.05, 5.0)
        return True

    def composition(self, *, tone: str, cjk: bool, turn: int, intensity: float = 0.0) -> str:
        """Build a fresh colloquial opener from particle + clause + optional tag.

        Not a fixed bank line: the pieces are independent slots and the pick
        depends on turn and affect intensity, so the same tone keeps changing.
        """
        key = tone if tone in ("concerned", "serious", "warm") else "serious"
        if cjk:
            spec = _COMPOSE_ZH[key]
            clauses = spec["clauses"]
            particles = spec["particles"]
            tags = spec["tags"]
            clause = clauses[turn % len(clauses)]
            particle = particles[(turn * 3) % len(particles)]
            tag = tags[(turn * 5 + 1) % len(tags)]
            # avoid an interjection directly followed by "真" or a duplicated lead
            if particle and clause.startswith(particle[:1]):
                particle = ""
            end = "。" if key == "concerned" else ("！" if intensity >= 0.7 else spec["ends"][turn % len(spec["ends"])])
            if end == "！" and tag:
                end = "。"
            if tag and _shares_two_chars(clause, tag):
                tag = ""
            body = f"{particle}{clause}"
            if tag:
                body = f"{body}，{tag}"
            return f"{body}{end} "
        spec = _COMPOSE_EN[key]
        clauses = spec["clauses"]
        particles = spec["particles"]
        tags = spec["tags"]
        clause = clauses[turn % len(clauses)]
        particle = particles[(turn * 3) % len(particles)]
        tag = tags[(turn * 5 + 1) % len(tags)]
        if tag and _shares_two_chars(clause, tag):
            tag = ""
        body = f"{particle}{clause}"
        if tag:
            body = f"{body}, {tag}"
        return f"{body}. "

    def observe_user_text(self, text: str) -> list[str]:
        """Pull short, reusable expressions from what the user wrote (particles, short clauses)."""
        found: list[str] = []
        for piece in re.split(r"[，,。.!！？?；;\n]+", text or ""):
            piece = piece.strip()
            if not piece or len(piece) > 10:
                continue
            if re.search(r"[啊呀嘛哈呢吧哦嗯唉嘿咯啦呗]$|^(哈哈+|嗯+|行|好|懂了|可以|确实|真的)", piece):
                found.append(piece)
                continue
            # short expressive sentence with an intensity cue (no particle needed)
            if len(piece) <= 8 and re.search(
                r"太.{0,4}(了|吧)|真是|好烦|好累|离谱|受不了|顶不住|无语|崩溃|委屈|气死|恶心|绝了", piece
            ):
                found.append(piece)
        return found[:3]

    def learn_from_user_text(self, text: str, *, function: str = "acknowledge") -> list[str]:
        """Learn up to 3 short user expressions as candidate phrases for this function."""
        adopted: list[str] = []
        for piece in self.observe_user_text(text):
            if self.learn_phrase(function, piece):
                adopted.append(piece)
        return adopted

    def learn_from_dialogue(self, user_message: str, *, tone: str = "neutral") -> list[str]:
        """Learn a restricted vocabulary of conversational markers."""
        # Don't turn private snippets, instructions or first-person disclosures into
        # future assistant utterances. Only adopt standalone conversational markers.
        adopted = []
        for piece in self.observe_user_text(user_message):
            if re.fullmatch(
                r"(?:确实|真的|好|懂了|可以|嗯{1,3}|行|对|是啊|有道理)[啊呀呢嘛哦吧啦]?", piece
            ) and self.learn_phrase("acknowledge", piece):
                adopted.append(piece)
        for cue, target in _INTENT_CUES:
            if cue in user_message:
                # Keep venting cues as observations, never as an assistant opener.
                if self.learn_phrase("expression" if target == "acknowledge" else target, cue):
                    adopted.append(cue)
                break
        return adopted

    def choose_opening(self, *, tone: str, cjk: bool, turn: int, intensity: float = 0.0) -> str:
        """Choose an acknowledgement phrase only when it adds something (not always)."""
        if tone in ("concerned", "serious", "warm") and (intensity >= 0.15 or self.profile.warmth >= 0.5):
            chosen = self.pick("acknowledge", cjk=cjk, turn=turn)
            if chosen:
                return chosen
        return ""

    def choose_closer(self, *, cjk: bool, turn: int) -> str:
        if self.profile.verbosity >= 0.5:
            return self.pick("close", cjk=cjk, turn=turn) or ""
        return ""

    def mark_used(self, response_id: str, function: str, lang: str, phrase: str, turn: int) -> None:
        self._recent.append(phrase)
        self._recent = self._recent[-8:]
        self._chosen_by_response.setdefault(response_id, []).append((function, phrase))
        if len(self._chosen_by_response) > 64:
            del self._chosen_by_response[next(iter(self._chosen_by_response))]
        self._last_turn = turn

    def feedback(self, response_id: str, signal: str, *, note: str = "") -> dict[str, Any]:
        """Update phrase weights and style from user signal (accepted|liked|corrected|disliked|ignored)."""
        chosen = self._chosen_by_response.get(response_id, [])
        gain_map = {"accepted": 1.25, "liked": 1.5, "corrected": 0.5, "disliked": 0.4, "ignored": 0.85}
        if signal not in gain_map:
            raise ValueError(f"unknown feedback signal: {signal}")
        gain = gain_map[signal]
        profile = self.profile
        profile.turns += 1
        if signal in ("accepted", "liked"):
            profile.accepted += 1
        elif signal in ("corrected", "disliked"):
            profile.corrected += 1
        else:
            profile.ignored += 1
        for function, phrase in chosen:
            key = f"{function}:{'zh' if _cjk(phrase) else 'en'}:{phrase}"
            profile.phrase_weights[key] = min(5.0, max(0.05, profile.weight(key) * gain))
        if signal in ("accepted", "liked"):
            profile.warmth = _clamp(profile.warmth + 0.03)
        elif signal in ("corrected", "disliked"):
            profile.directness = _clamp(profile.directness + 0.04)
            profile.warmth = _clamp(profile.warmth - 0.02)
        if note:
            lower = note.lower()
            if re.search(
                r"太(?:直白|生硬|冷漠)|别.{0,4}(?:直白|生硬|命令式)|温柔一点|语气柔和|委婉一点|"
                r"too blunt|gentler|softer tone",
                lower,
            ):
                profile.directness = _clamp(profile.directness - 0.14)
                profile.warmth = _clamp(profile.warmth + 0.10)
            if any(k in lower for k in ("太长", "简短", "简明", "简洁", "精简", "shorter", "direct", "直接")):
                profile.verbosity = _clamp(profile.verbosity - 0.08)
            if any(k in lower for k in ("太短", "太简略", "详细", "展开", "detail", "too short", "more")):
                profile.verbosity = _clamp(profile.verbosity + 0.08)
            if any(k in lower for k in ("太官方", "ai", "套话", "机械")):
                profile.directness = _clamp(profile.directness + 0.06)
                profile.warmth = _clamp(profile.warmth + 0.03)
        return {
            "signal": signal,
            "updated": [f"{fn}:{ph}" for fn, ph in chosen],
            "profile": profile.to_dict(),
        }

    def export(self) -> dict[str, Any]:
        return {"profile": self.profile.to_dict(), "recent": list(self._recent), "chosen": self._chosen_by_response}

    @classmethod
    def from_export(cls, data: dict[str, Any], *, seed: int | None = None) -> VoiceLearner:
        learner = cls(profile=VoiceProfile.from_dict(data.get("profile") or {}), seed=seed)
        learner._recent = list(data.get("recent") or [])[-8:]
        learner._chosen_by_response = dict(list(data.get("chosen", {}).items())[-64:])
        return learner

    def save(self, path: str | Path) -> None:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(self.export(), ensure_ascii=False, indent=2), encoding="utf-8")

    @classmethod
    def load(cls, path: str | Path, *, seed: int | None = None) -> VoiceLearner:
        target = Path(path)
        if not target.exists():
            return cls(seed=seed)
        data = json.loads(target.read_text(encoding="utf-8"))
        return cls.from_export(data, seed=seed)


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _shares_two_chars(a: str, b: str) -> bool:
    return any(a[i : i + 2] in b for i in range(max(0, len(a) - 1)))


def _cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)
