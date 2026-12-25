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
        options = list(self.phrases.get(function, {}).get(lang, ()))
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
