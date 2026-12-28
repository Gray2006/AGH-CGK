"""Explicit local notes. Use a separate protected plaintext database per user."""

import re
import sqlite3
from contextlib import closing

from .open_memory import DAY, DENY
from .semantic import SemanticDetector


def pairs(text):
    return {word[i : i + 2] for word in re.findall(r"\w+", text.casefold()) for i in range(len(word) - 1)}


class LocalNotebook:
    def __init__(self, path, *, local_encoder=None):
        self.path = path
        self.encoder = local_encoder

    def score(self, q, body, detector):
        if q.casefold() in body.casefold():
            return 1.0
        common = len(pairs(q) & pairs(body))
        lexical = min(0.94, common / max(2, len(pairs(q))) ** 0.5 * 0.55) if common >= 2 else 0
        a, b = detector._vector(q), detector._vector(body)
        cosine = sum(x * y for x, y in zip(a, b, strict=True)) if a and len(a) == len(b) else 0
        return max(lexical, cosine)

    def handle(self, message, now, private=False):
        match = re.fullmatch(r"(?:请|帮我)?(记住|回忆|更正|忘掉)[，：:](.*)", message.strip(), re.S)
        if not match:
            return None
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
        if action == "更正":
            q, _, replacement = q.partition("→")
            q, replacement = q.strip(), replacement.strip()
            if min(len(q), len(replacement)) < 2:
                return "invalid", "用“原关键词→新内容”告诉我改哪条。"
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA secure_delete=ON")
            db.execute("CREATE TABLE IF NOT EXISTS notes(body TEXT UNIQUE, at INTEGER)")
            db.execute("DELETE FROM notes WHERE at < ?", (now - 90 * DAY,))
            rows = [row[0] for row in db.execute("SELECT body FROM notes WHERE at <= ?", (now,))]
            if action == "记住":
                if len(rows) >= 64 and q not in rows:
                    return "full", "笔记满了。"
                db.execute("INSERT OR REPLACE INTO notes VALUES (?,?)", (q, now))
                return "saved", "记下了。"
            if action == "回忆":
                detector = SemanticDetector(self.encoder)
                ranked = sorted(((self.score(q, b, detector), b) for b in rows), reverse=True)
                if not ranked or ranked[0][0] < 0.63:
                    return "missing", "没找到这条笔记。"
                if len(ranked) > 1 and ranked[0][0] - ranked[1][0] < 0.12:
                    return "ambiguous", "有几条都很像，还记得别的关键词吗？"
                return "recalled", f"你当时写的是「{ranked[0][1]}」。"
            matches = [b for b in rows if q in b]
            if len(matches) != 1:
                return "unresolved", "能再给个关键词吗？"
            if action == "忘掉":
                db.execute("DELETE FROM notes WHERE body=?", matches)
                return "deleted", "删掉了。"
            if replacement in rows:
                return "duplicate", "这条已经有了。"
            db.execute("UPDATE notes SET body=?,at=? WHERE body=?", (replacement, now, matches[0]))
            return "updated", "改好了。"
