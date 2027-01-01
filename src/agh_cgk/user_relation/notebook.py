"""Explicit notes and opt-in observations. Use a separate protected plaintext database per user."""

import re
import sqlite3
from contextlib import closing
from pathlib import Path

from ..semantics import extract
from . import everyday
from .native_memory import NotebookLexicalBackend
from .open_memory import DAY, DENY
from .semantic import SemanticDetector


def pairs(text):
    return {word[i : i + 2] for word in re.findall(r"\w+", text.casefold()) for i in range(len(word) - 1)}


class LocalNotebook:
    def __init__(
        self, path, *, local_encoder=None, automatic=False, lexical_backend: NotebookLexicalBackend | None = None
    ):
        self.automatic = automatic is True
        self.path = path
        self.encoder = local_encoder
        self.lexical_backend = lexical_backend
        self._last_lexical_status = None

    @property
    def lexical_backend_status(self):
        return self._last_lexical_status

    def score(self, q, body, detector):
        if q.casefold() in body.casefold():
            return 1.0
        common = len(pairs(q) & pairs(body))
        lexical = min(0.94, common / max(2, len(pairs(q))) ** 0.5 * 0.55) if common >= 2 else 0
        a, b = detector._vector(q), detector._vector(body)
        cosine = sum(x * y for x, y in zip(a, b, strict=True)) if a and len(a) == len(b) else 0
        return max(lexical, cosine)

    _original_score = score

    def _rank_notes(self, query, rows, detector):
        # Preserve overridden scoring implementations and the original public
        # score() method. The opt-in path only replaces lexical pair counting.
        self._last_lexical_status = None
        if (
            self.lexical_backend is not None
            and type(self) is LocalNotebook
            and getattr(self.score, "__func__", None) is LocalNotebook._original_score
        ):
            attempt = self.lexical_backend.measure(query, rows)
            self._last_lexical_status = attempt.status
            if attempt.counts is not None:
                ranked = []
                for body, common in zip(rows, attempt.counts, strict=True):
                    if common is None:
                        ranked.append((1.0, body))
                        continue
                    # Exact original Python float operation order and vector
                    # provider call order. Direct substring rows skip vectors.
                    lexical = (
                        min(0.94, common / max(2, attempt.denominator_pairs) ** 0.5 * 0.55)
                        if common >= 2
                        else 0
                    )
                    a, b = detector._vector(query), detector._vector(body)
                    cosine = sum(x * y for x, y in zip(a, b, strict=True)) if a and len(a) == len(b) else 0
                    ranked.append((max(lexical, cosine), body))
                return sorted(ranked, reverse=True)
        return sorted(((self.score(query, body, detector), body) for body in rows), reverse=True)

    def observe(self, message, now):
        if not self.automatic:
            return None
        try:
            if old := everyday.withdrawal(message):
                return self._access("withdraw", old, now)[0]
            if "喜欢" in message and ("改" in message or "前的事" in message):
                claims = extract(message, "self", now)
                if claims and claims[0].relation == "喜欢" and claims[0].status == "historical":
                    old = "我喜欢" + claims[0].value
                    updated = everyday.observation(message)
                    if updated and updated.startswith("我现在改"):
                        return self._access("replace_observation", (old, updated), now)[0]
                    if self.path and Path(self.path).exists():
                        self._access("withdraw", old, now)
                    return None
            if body := everyday.observation(message):
                return self._access("observe", body, now)[0]
        except sqlite3.Error:
            # A failed optional write must not lose an already generated reply.
            return "unavailable"
        return None

    def forget_observations(self):
        """Clear only automatically retained snippets, including expired entries."""
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("DROP TABLE IF EXISTS observations")

    def _recall(self, query, rows):
        detector = SemanticDetector(self.encoder)
        ranked = []
        terms = everyday.terms(query)
        if re.search(r"不|没|哪天|什么时候|几号", query):
            return "missing", "这点我没记清。"
        for body in rows:
            if everyday.fill(query, body):
                ranked.append((1.0, body, True, 0.0))
                continue
            if not terms:
                continue
            overlap = len(terms & everyday.terms(body)) / len(terms)
            a, b = detector._vector(query), detector._vector(body)
            cosine = sum(x * y for x, y in zip(a, b, strict=True)) if a and len(a) == len(b) else 0
            # Syntax ("我最近在学") alone doesn't count as evidence.
            ranked.append((max(cosine, overlap), body, overlap >= 0.64 or cosine >= 0.76, cosine))
        ranked.sort(reverse=True)
        if not ranked or ranked[0][0] < 0.60:
            return "missing", "这点我没记清。"
        score, body, direct, cosine = ranked[0]
        gap = score - ranked[1][0] if len(ranked) > 1 else 1.0
        if gap < 0.12:
            return "ambiguous", "有几件事都对得上，你指哪一件？"
        if direct:
            return "recalled", everyday.answer(query, body)
        # Mid-confidence matches need meaningful alternatives, a clear
        # margin and an actual vector. They are never asserted as facts.
        if len(ranked) >= 4 and gap >= 0.16 and cosine >= 0.60:
            return "confirm", f"你指的是「{body}」这件事吗？"
        return "missing", "这点我没记清。"

    def handle(self, message, now, private=False):
        match = re.fullmatch(r"(?:请|帮我)?(记住|回忆|更正|忘掉)[，：:](.*)", message.strip(), re.S)
        if not match:
            query = everyday.recall_query(message) if self.automatic else None
            if not query:
                return None
            if private or DENY.search(query):
                return "missing", "这点我没记清。"
            return self._access("recall", query, now)
        if private:
            return "private", "隐私模式下没有读写笔记。"
        action, q = match.groups()
        q = q.strip().rstrip("。？?")
        if (
            not 2 <= len(q) <= 200
            or DENY.search(q if re.search(r"手机号|\d|[零一二三四五六七八九]{4}", q) else q.replace("手机", "设备"))
            or re.search(r"验证码|密钥|银行卡|电话|口令|@|https?://|\d{6}|[<>\x00-\x1f]", q)
        ):
            return "blocked", "这条没有处理。"
        return self._access(action, q, now)

    def _access(self, action, q, now):
        if action == "更正":
            q, _, replacement = q.partition("→")
            q, replacement = q.strip(), replacement.strip()
            if min(len(q), len(replacement)) < 2:
                return "invalid", "用“原关键词→新内容”告诉我改哪条。"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("BEGIN IMMEDIATE")
            db.execute("CREATE TABLE IF NOT EXISTS notes(body TEXT UNIQUE, at INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS observations(body TEXT UNIQUE, at INTEGER)")
            db.execute("DELETE FROM notes WHERE at < ?", (now - 90 * DAY,))
            db.execute("DELETE FROM observations WHERE at < ?", (now - 90 * DAY,))
            observed = [r[0] for r in db.execute("SELECT body FROM observations WHERE at<=?", (now,))]
            if action == "replace_observation":
                old, q = q
                for body in tuple(observed):
                    if everyday.canonical(body) == old:
                        db.execute("DELETE FROM observations WHERE body=?", (body,))
                        observed.remove(body)
                action = "observe"
            if action == "withdraw":
                for body in observed:
                    if everyday.canonical(body) == q:
                        db.execute("DELETE FROM observations WHERE body=?", (body,))
                return "withdrawn", ""
            if action == "observe":
                if len(observed) >= 32 and q not in observed:
                    return "full", ""
                db.execute("INSERT OR REPLACE INTO observations VALUES (?,?)", (q, now))
                return "observed", ""
            if action == "recall":
                return self._recall(q, observed)
            rows = [r[0] for r in db.execute("SELECT body FROM notes WHERE at<=?", (now,))]
            if action == "记住":
                if len(rows) >= 64 and q not in rows:
                    return "full", "笔记满了。"
                db.execute("INSERT OR REPLACE INTO notes VALUES (?,?)", (q, now))
                return "saved", "记下了。"
            if action == "回忆":
                detector = SemanticDetector(self.encoder)
                ranked = self._rank_notes(q, rows, detector)
                if not ranked or ranked[0][0] < 0.63:
                    return "missing", "没找到这条笔记。"
                if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.12:
                    return "ambiguous", "有几条都很像，还记得别的关键词吗？"
                return "recalled", f"你当时写的是「{ranked[0][1]}」。"
            matches = [b for b in set(rows + observed) if q in b]
            if len(matches) != 1:
                return "unresolved", "能再给个关键词吗？"
            if action == "忘掉":
                db.execute("DELETE FROM notes WHERE body=?", matches)
                db.execute("DELETE FROM observations WHERE body=?", matches)
                return "deleted", "删掉了。"
            if replacement in rows + observed:
                return "duplicate", "这条已经有了。"
            if matches[0] in observed:
                if everyday.observation(replacement) != replacement:
                    return "blocked", "请用完整的第一人称陈述更正。"
                db.execute("UPDATE observations SET body=?,at=? WHERE body=?", (replacement, now, matches[0]))
            db.execute("UPDATE notes SET body=?,at=? WHERE body=?", (replacement, now, matches[0]))
            return "updated", "改好了。"
