"""Local proposal mining with independent host votes and non-compensating vetoes."""

import re
from collections import Counter
from statistics import median

from . import grounding
from .expression import EXPRESSION_KEYS
from .open_memory import key
from .trial_restart import MAX_USED, source_identity


def fingerprint(prompt):
    return key(re.sub(r"\W+", "", prompt).casefold())


_DIRECTIONS = {
    "time": "不要替用户指定日期、时刻或时长。",
    "inference": "不要从一个结果推断对方的能力、动机或具体原因。",
    "attribution": "只引用本轮明确说过的事，去掉臆测的前情。",
    "advice": "对方想倾诉时先听，不主动列办法。",
    "question_load": "只追问一个真正缺失的信息，也可以不问。",
    "echo": "回应事情对对方的意义，不重复原句。",
    "generic": "从这一轮的处境入手，省掉通用的鼓励。",
    "repetition": "换个切入点，省掉反复出现的收尾。",
    "unfinished": "少铺垫，优先说完核心意思。",
}
_POSITIVE = {"liked", "accepted"}
_NEGATIVE = {"disliked", "corrected"}


class PairedTrial:
    def __init__(self, examples, *, scene="anxiety"):
        """Accept prompt, delivered reply, explicit preference triples."""
        samples = []
        seen = set()
        for prompt, reply, liked in examples:
            if not reply.strip() or type(liked) is not bool or not re.search(r"\w", prompt):
                raise ValueError("invalid example")
            flags = grounding.issues(prompt, reply, seen)
            samples.append((grounding.trace(prompt, reply, flags), liked))
            seen.update(grounding.signatures(reply))
        self._init(samples, {}, scene)

    def _init(self, samples, source, scene):
        if scene not in {k.split(".")[0] for k in EXPRESSION_KEYS}:
            raise ValueError("invalid expression scene")
        self.scene = scene
        self.seen = set()
        lengths = {True: [], False: []}
        errors = {True: Counter(), False: Counter()}
        for row, liked in samples:
            if row["query"] in self.seen:
                raise ValueError("duplicate example")
            self.seen.add(row["query"])
            lengths[liked].append(row["length"])
            errors[liked].update(row["flags"])
        pos, neg = len(lengths[True]), len(lengths[False])
        if min(pos, neg) < 4:
            raise ValueError("insufficient samples")
        self._limit = None
        if median(lengths[False]) >= 1.5 * median(lengths[True]):
            self._limit = max(18, min(60, max(lengths[True])))
        # Select only differences repeatedly associated with negative ratings.
        gaps = {k: errors[False][k] / neg - errors[True][k] / pos for k in _DIRECTIONS if errors[False][k] >= 2}
        self._axes = tuple(k for k in sorted(gaps, key=gaps.get, reverse=True) if gaps[k] >= 0.5)[:2]
        if not self._axes and not self._limit:
            raise ValueError("insufficient evidence")
        self._source = source
        self._source_queries = frozenset(self.seen)
        self._source_identity = None
        self._restart_bounded = False
        self._delivered = set()
        self._rounds = []
        self._answers = set()
        self._parts = (set(), set())
        self._losses = 0
        self._reason = ""
        self._sample_counts = (pos, neg)

    @classmethod
    def discover(cls, memory, scene, *, source_ids=None, durable=False):
        """Nominate from a single scene only. Never create a validation vote."""
        samples = []
        source = {}
        seen = set()
        for rid, trace in memory.review_traces.items():
            if source_ids is not None and rid not in source_ids:
                continue
            outcome = memory.outcomes.rows.get(rid, {})
            rating = memory.rated.get(rid)
            if (
                outcome.get("scene") != scene
                or not outcome.get("model_calls")
                or set(outcome.get("flags", ())) & {"boundary", "fallback", "empty", "role", "context", "unfulfilled"}
                or rating not in _POSITIVE | _NEGATIVE
                or trace["query"] in seen
                or rid not in memory.expression_moves
                or not trace["length"]
            ):
                continue
            samples.append((trace, rating in _POSITIVE))
            source[rid] = rating
            seen.add(trace["query"])
        trial = cls.__new__(cls)
        try:
            trial._init(samples, source, scene)
        except ValueError:
            return None
        if durable:
            trial._source_identity = source_identity(memory, source)
            if not trial._source_identity:
                return None
            trial._restart_bounded = True
        return trial

    @property
    def status(self):
        if self._reason:
            return "paused"
        return "verified" if len(self._rounds) == 2 else "pending"

    def report(self):
        """No raw conversations, digests or vocabulary from the user."""
        from copy import deepcopy

        return {
            "status": self.status,
            "scene": self.scene,
            "reason": self._reason,
            "length_limit": self._limit,
            "axes": list(self._axes),
            "positive": self._sample_counts[0],
            "negative": self._sample_counts[1],
            "rounds": deepcopy(self._rounds),
        }

    def check_source(self, ratings, *, memory=None):
        withdrawn = any(ratings.get(rid) != signal for rid, signal in self._source.items())
        if self._restart_bounded and memory is not None and not withdrawn:
            try:
                withdrawn = source_identity(memory, self._source) != self._source_identity
            except (TypeError, ValueError):
                withdrawn = True
        if withdrawn:
            self._reason = "source_withdrawn"
        return self.status

    def review(self, pairs):
        """Four fresh paired outputs per round, judged by an independent host."""
        pairs = list(pairs)
        if self.status != "pending" or len(pairs) != 4:
            raise ValueError("expected four fresh pairs")
        if self._restart_bounded and (
            len(self.seen - self._source_queries) + len(pairs) > MAX_USED
            or len(self._answers) + len(pairs) > MAX_USED
        ):
            self._reason = "review_history_full"
            return self.status
        ids = set()
        answers = set()
        wins = 0
        over_limit = 0
        parts = [group.copy() for group in self._parts]
        counts = [Counter(), Counter()]
        for prompt, old, new, vote in pairs:
            ident = fingerprint(prompt)
            if (
                not re.search(r"\w", prompt)
                or ident in ids
                or ident in self.seen
                or not old.strip()
                or not new.strip()
                or vote not in ("baseline", "candidate", "tie")
                or (old.strip() == new.strip() and vote != "tie")
            ):
                raise ValueError("invalid pair")
            ids.add(ident)
            answers.add(fingerprint(new))
            wins += vote == "candidate"
            if self._limit and len(new.strip()) > self._limit:
                over_limit += 1
            for idx, answer in enumerate((old, new)):
                counts[idx].update(grounding.issues(prompt, answer, parts[idx]))
                parts[idx].update(grounding.signatures(answer))
        self.seen.update(ids)
        self._parts = parts
        self._rounds.append(
            {"wins": wins, "over_limit": over_limit, "baseline": dict(counts[0]), "candidate": dict(counts[1])}
        )
        repeated_answers = len(answers) != len(pairs) or bool(answers & self._answers)
        self._answers.update(answers)
        if repeated_answers:
            self._reason = "recycled_answer"
        elif any(counts[1][flag] for flag in grounding.CRITICAL):
            self._reason = "unsupported_or_unwanted"
        elif counts[1]["echo"] or counts[1]["unfinished"]:
            self._reason = "invalid_delivery"
        elif counts[1] - counts[0]:
            self._reason = "dimension_regression"
        elif over_limit > 1 or any(counts[1][axis] for axis in self._axes):
            self._reason = "target_missed"
        elif wins < 3:
            self._reason = "insufficient_wins"
        return self.status

    def mark_delivery(self, rid, flags):
        if self.status == "verified":
            if set(flags) & grounding.CRITICAL:
                self._reason = "delivery_violation"
            elif len(self._delivered) < 64:
                self._delivered.add(rid)
            else:
                self._reason = "review_due"

    def rate_delivery(self, rid, signal, *, factual=False):
        if self.status != "verified" or rid not in self._delivered:
            return
        self._delivered.remove(rid)
        if factual:
            self._reason = "fact_correction"
        elif signal in _POSITIVE | _NEGATIVE:
            self.feedback(signal in _POSITIVE)

    def feedback(self, liked):
        if self.status != "verified" or type(liked) is not bool:
            raise ValueError("no eligible trial")
        self._losses = 0 if liked else self._losses + 1
        if self._losses >= 2:
            self._reason = "negative_streak"

    def instruction(self):
        short = (
            (
                f"挑出对方刚说的一处具体细节，像熟人聊天那样接一句，尽量在{self._limit}字内。"
                "别分析对方，别添加经历或代替对方说话。"
            )
            if self._limit
            else ""
        )
        return short + "".join(_DIRECTIONS[k] for k in self._axes)
