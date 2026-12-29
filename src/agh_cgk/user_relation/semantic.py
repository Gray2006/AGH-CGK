"""Conservative concept-level duplicate detection and optional local embeddings."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

# Near-synonymous conversational moves, not a universal semantic model.
_CONCEPTS = {
    "pause": r"缓一缓|缓缓|慢慢来|不必急|不用急|先休息|歇一歇|歇会|放松一下|休息一下|take (?:it slow|a break)|no rush",
    "validate": (
        r"理解你的感受|懂你的感受|体会你的心情|能理解|很正常|可以理解|"
        r"understand (?:your feelings|how you feel)"
    ),
    "space": r"给自己.{0,4}时间|留.{0,4}空间|有表达空间|允许.{0,8}感受|不用急着.{0,4}振作|give yourself (?:time|space)",
    "effort": r"已经尽力|付出的努力|努力没有白费|看见.{0,5}努力|you've worked hard|your effort",
    "reassure": r"相信自己|一切都会好|你一定能|你会没事|you got this|everything will be fine",
    "listen": r"你说我听|我先听着|我听着|继续说|你愿意说|I'm listening|tell me more",
    "choice": r"可以考虑|不妨|试试看|如果你愿意|you could|if you want",
}
_FACT = re.compile(
    r"\d|周[一二三四五六日天]|星期|日期|金额|价格|地址|会议|函数|代码|命令|公式|安全|用药|"
    r"\b(?:usd|eur|monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b",
    re.I,
)


def concepts(text: str) -> frozenset[str]:
    return frozenset(key for key, pattern in _CONCEPTS.items() if re.search(pattern, text, re.I))


def _normalize(text: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fff]", "", text.casefold())


# Fixed IDs, not user text, hashes, or embeddings. Full-match only: a reply
# that includes concrete details is not a stock motif even if it opens alike.
_MOTIF_PATTERNS = {
    "validation": (
        r"(?:我(?:很|能|可以|完全)?理解你(?:的感受|的心情)?|我懂你(?:的感受|的心情)?|"
        r"我能体会你的心情|这很正常)"
    ),
    "reassurance": r"(?:加油|相信自己|别担心|一切都会好起来的|你会没事的|继续加油)",
    "pause": r"(?:慢慢来|不用急|不必急|先休息(?:一下)?|缓一缓|歇一歇)",
}
MOTIFS = frozenset(_MOTIF_PATTERNS)


def generic_motif(text: str) -> str:
    clauses = [part.strip() for part in re.split(r"[，。！、；,.!;]+", text.strip()) if part.strip()]
    if not clauses or len(clauses) > 3:
        return ""
    for key, pattern in _MOTIF_PATTERNS.items():
        if all(re.fullmatch(pattern, clause) for clause in clauses):
            return key
    return ""


def durable_motif_repeat(text: str, recent: list[str]) -> bool:
    motif = generic_motif(text)
    return bool(motif and recent[-5:].count(motif) >= 2)


@dataclass
class SemanticDetector:
    """Optional host-supplied encoder must run locally; this class does no I/O.

    Default compares bounded known concepts plus reply shape. The embedding
    option is cosine similarity, not proof of semantic equivalence.
    """

    encoder: Callable[[str], Sequence[float]] | None = field(default=None, repr=False)
    threshold: float = 0.88
    _cache: dict[str, tuple[float, ...]] = field(default_factory=dict, init=False, repr=False)

    def __post_init__(self):
        if not 0.8 <= self.threshold <= 1:
            raise ValueError("semantic threshold must be 0.8..1")

    _provider: object = field(default=None, init=False, repr=False, compare=False)

    def clear(self):
        self._cache.clear()
        self._provider = None

    def _vector(self, text: str) -> tuple[float, ...]:
        if self.encoder is not self._provider:
            self.clear()
            self._provider = self.encoder
        text = text[:800]
        key = hashlib.sha256(text.encode()).hexdigest()
        if key in self._cache:
            self._cache[key] = self._cache.pop(key)
            return self._cache[key]
        if self.encoder is None:
            return ()
        try:
            values = tuple(float(x) for x in self.encoder(text))
            if not 2 <= len(values) <= 4096 or not all(math.isfinite(x) for x in values):
                return ()
            norm = math.sqrt(sum(x * x for x in values))
            if not norm or not math.isfinite(norm):
                return ()
            values = tuple(x / norm for x in values)
        except Exception:
            return ()  # A provider failure must not block a dialogue answer.
        self._cache[key] = values
        if len(self._cache) > 24:
            del self._cache[next(iter(self._cache))]
        return values

    def similarity(self, a: str, b: str) -> float:
        ca, cb = concepts(a), concepts(b)
        # Choice words are grammatical wrappers when a substantive move is present.
        if len(ca) > 1:
            ca = ca - {"choice"}
        if len(cb) > 1:
            cb = cb - {"choice"}
        lexical = 0.0
        if ca and ca == cb and max(len(_normalize(a)), len(_normalize(b))) <= 34:
            # Require both to be short, predominantly generic moves.
            lexical = 0.92
        elif len(ca & cb) >= 2:
            lexical = len(ca & cb) / len(ca | cb)
        if self.encoder:
            va, vb = self._vector(a), self._vector(b)
            if va and len(va) == len(vb):
                lexical = max(lexical, sum(x * y for x, y in zip(va, vb, strict=True)))
        return min(1.0, max(0.0, lexical))

    def repeats(self, reply: str, recent: list[str]) -> bool:
        if len(_normalize(reply)) < 6 or _FACT.search(reply):
            return False
        return any(
            len(_normalize(old)) >= 6 and not _FACT.search(old) and self.similarity(reply, old) >= self.threshold
            for old in recent[-5:]
        )


class LocalEmbeddingEncoder:
    """Optional Chinese ONNX embedding adapter, loading only supplied local files."""

    def __init__(self, path: str, *, threads: int = 2):
        from pathlib import Path

        where = Path(path)
        if not (where / "model_optimized.onnx").is_file() or not (where / "tokenizer.json").is_file():
            raise FileNotFoundError("provide a local BGE-small-zh-v1.5 ONNX model and tokenizer")
        from fastembed import TextEmbedding

        self.model = TextEmbedding(
            model_name="BAAI/bge-small-zh-v1.5",
            specific_model_path=str(where),
            local_files_only=True,
            threads=threads,
            providers=["CPUExecutionProvider"],
        )

    def __call__(self, text: str) -> Sequence[float]:
        return next(self.model.embed([text[:800]], batch_size=1)).tolist()
