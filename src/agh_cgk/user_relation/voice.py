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
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_PHRASES: dict[str, dict[str, tuple[str, ...]]] = {
    "acknowledge": {
        "zh": (
            "听着就沉。 ",
            "这确实不好受。 ",
            "换我也有点顶不住。 ",
            "嗯，这事儿搁谁身上都堵。 ",
            "够呛。 ",
            "我懂那种卡住的感觉。 ",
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
        "zh": ("我以前也踩过类似的坑。", "我自己碰到这种也会烦。", "说实话这题我也拿不准。"),
        "en": ("I've hit something similar before.", "This would annoy me too.", "Honestly, I'm not sure either."),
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

    def weight(self, key: str) -> float:
        return self.phrase_weights.get(key, 1.0)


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
            learned.pop(0)
        self.profile.phrase_weights[f"{function}:{'zh' if _cjk(phrase) else 'en'}:{phrase}"] = weight
        return True

    def composition(self, *, tone: str, cjk: bool, turn: int) -> str:
        """Build a fresh short opener by combining a stem with a particle/variant (not in the bank)."""
        if cjk:
            stems = {
                "concerned": ("这事儿确实", "听着", "换我", "搁谁身上都"),
                "serious": ("行，那", "那就", "我直说", "咱"),
                "warm": ("嗯", "可以", "懂了", "不错"),
            }
            tails = {
                "concerned": ("堵得慌", "挺难受", "有点顶不住", "不好受"),
                "serious": ("按事实来", "说清楚", "直接说", "不绕了"),
                "warm": ("这挺好啊", "有点意思", "挺好", "不赖"),
            }
            seps = ("，", "，", " ")
        else:
            stems = {
                "concerned": ("Yeah, that's", "That's", "Honestly,", "Man,"),
                "serious": ("Fair,", "Right,", "Okay,", "Look,"),
                "warm": ("Nice,", "Alright,", "Good,", "Ha,"),
            }
            tails = {
                "concerned": ("a rough one", "heavy", "a lot", "tough"),
                "serious": ("let's be straight", "let's look", "I hear you", "straight up"),
                "warm": ("that's good", "I like it", "fair enough", "makes sense"),
            }
            seps = (" ",)
        stems_t = stems.get(tone, stems["serious"])
        tails_t = tails.get(tone, tails["serious"])
        s_i = turn % len(stems_t)
        t_i = (turn // 2) % len(tails_t)
        sep = seps[turn % len(seps)]
        return f"{stems_t[s_i]}{sep}{tails_t[t_i]}。 " if cjk else f"{stems_t[s_i]} {tails_t[t_i]}. "

    def observe_user_text(self, text: str) -> list[str]:
        """Pull short, reusable expressions from what the user wrote (particles, short clauses)."""
        import re

        found: list[str] = []
        for piece in re.split(r"[，,。.!！？?；;\n]+", text or ""):
            piece = piece.strip()
            if not piece or len(piece) > 10:
                continue
            if re.search(r"[啊呀嘛哈呢吧哦嗯唉嘿咯啦呗]$|^(哈哈+|嗯+|行|好|懂了|可以|确实|真的)", piece):
                found.append(piece)
        return found[:3]

    def learn_from_user_text(self, text: str, *, function: str = "acknowledge") -> list[str]:
        """Learn up to 3 short user expressions as candidate phrases for this function."""
        adopted: list[str] = []
        for piece in self.observe_user_text(text):
            if self.learn_phrase(function, piece):
                adopted.append(piece)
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
        key = f"{function}:{lang}:{phrase}"
        self.profile.phrase_weights[key] = min(5.0, self.profile.weight(key) * 1.02)
        self._recent.append(phrase)
        self._recent = self._recent[-8:]
        self._chosen_by_response.setdefault(response_id, []).append((function, phrase))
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
            if any(k in lower for k in ("太短", "简短", "short", "direct", "直接")):
                profile.verbosity = _clamp(profile.verbosity - 0.08)
            if any(k in lower for k in ("再详细", "展开", "detail", "more")):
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
        return {"profile": self.profile.to_dict(), "recent": list(self._recent)}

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
        learner = cls(profile=VoiceProfile.from_dict(data.get("profile") or {}), seed=seed)
        learner._recent = list(data.get("recent") or [])
        return learner


def _clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    return max(low, min(high, value))


def _cjk(text: str) -> bool:
    return any("\u4e00" <= ch <= "\u9fff" for ch in text)
