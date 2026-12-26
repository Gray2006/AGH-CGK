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


_COMPOSE_ZH = {
    "concerned": [
        ("这搁谁身上都", ("顶不住", "难受", "堵得慌", "不好消化")),
        ("听着就", ("堵", "闷", "难受", "不是滋味")),
        ("换我", ("也得缓一会儿", "也会烦", "也顶不住", "也坐不住")),
        ("唉，", ("真够呛", "这可不好办", "是挺熬人的")),
        ("啧，", ("又是这个", "够折腾的", "真不省心")),
    ],
    "serious": [
        ("那就", ("不绕了", "直说", "摊开讲")),
        ("行，", ("我直说", "按事实来", "说重点")),
        ("我", ("直说了", "说句实在的", "不兜圈子")),
        ("咱", ("先把事说清", "把话挑明", "看事实")),
    ],
    "warm": [
        ("嗯", ("这不错", "可以啊", "挺好")),
        ("诶，", ("有点意思", "这可以", "不赖")),
        ("不错", ("啊", "嘛", "嗯")),
        ("那", ("挺好", "可以", "稳了")),
    ],
}
_COMPOSE_EN = {
    "concerned": [
        ("That's", ("a rough one", "heavy", "a lot to carry", "tough")),
        ("Yeah,", ("that stings", "that's rough", "that's hard", "that sucks")),
        ("Honestly,", ("that sounds exhausting", "that's a lot", "I get why that's frustrating")),
    ],
    "serious": [
        ("Okay,", ("let's be straight", "straight up", "let's look at it")),
        ("Right,", ("let's not dance around it", "here's the thing", "let me be direct")),
        ("Look,", ("the facts first", "here's what I see", "no sugar-coating")),
    ],
    "warm": [
        ("Nice,", ("that works", "I like it", "that's a good one")),
        ("Ha,", ("fair enough", "okay, I see it", "that's solid")),
        ("Alright,", ("good", "that's clean", "nice")),
    ],
}

_COMPOSE_LEAD_ZH = {
    "concerned": ("", "嗯，", "唉，", "诶，"),
    "serious": ("", "嗯，", "行，", "诶，"),
    "warm": ("", "诶，", "嗯，", "哟，"),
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
            learned.pop(0)
        self.profile.phrase_weights[f"{function}:{'zh' if _cjk(phrase) else 'en'}:{phrase}"] = weight
        return True

    def composition(self, *, tone: str, cjk: bool, turn: int) -> str:
        """Compose a colloquial opener from stem + tail + optional particle, not from the fixed bank."""
        key = tone if tone in ("concerned", "serious", "warm") else "serious"
        if cjk:
            pool = _COMPOSE_ZH[key]
            stem, tails = pool[turn % len(pool)]
            tail = tails[(turn // 3) % len(tails)]
            particle = ("", "", "吧", "啊", "呢")[turn % 5]
            leads = _COMPOSE_LEAD_ZH[key]
            lead = leads[(turn // 2) % len(leads)]
            # do not stack a lead on a stem that already opens with an interjection/particle
            if stem[:1] in "唉啧诶嗯行那咱我":
                lead = ""
            if particle and not tail.endswith(("吧", "啊", "呢")):
                tail = tail + particle
            return f"{lead}{stem}{tail}。 "
        pool = _COMPOSE_EN[key]
        stem, tails = pool[turn % len(pool)]
        tail = tails[(turn // 3) % len(tails)]
        return f"{stem} {tail}. "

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
        """Adopt short user expressions under a function inferred from the current tone.

        Negative/concerned tone -> acknowledge; serious -> pivot; warm -> close.
        """
        function = {"concerned": "acknowledge", "serious": "pivot", "warm": "close"}.get(tone, "acknowledge")
        adopted = self.learn_from_user_text(user_message, function=function)
        # intent-level cues: short spans like "谢谢"/"辛苦了" are usable as closers, "烦死" as acknowledgements
        for cue, target in _INTENT_CUES:
            if cue in (user_message or ""):
                if self.learn_phrase(target, cue):
                    adopted.append(cue)
                for piece in self.observe_user_text(user_message):
                    if cue in piece and self.learn_phrase(target, piece):
                        adopted.append(piece)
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
