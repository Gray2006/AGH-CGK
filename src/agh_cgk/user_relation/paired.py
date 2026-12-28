"""Host-reviewed paired trials. Mechanical metrics cannot submit votes."""

import re
from statistics import median

from .open_memory import key


def fingerprint(prompt):
    return key(re.sub(r"\W+", "", prompt))


class PairedTrial:
    def __init__(self, examples):
        """Discover a length preference from (prompt, delivered reply, liked) triples."""
        self.seen = set()
        groups = {True: [], False: []}
        for prompt, reply, liked in examples:
            ident = fingerprint(prompt)
            if not reply.strip() or type(liked) is not bool or ident in self.seen or not re.search(r"\w", prompt):
                raise ValueError("invalid or duplicate example")
            self.seen.add(ident)
            groups[liked].append(len(reply.strip()))
        if min(map(len, groups.values())) < 4 or median(groups[False]) < 1.5 * median(groups[True]):
            raise ValueError("insufficient evidence for shorter replies")
        self._limit = max(18, min(60, max(groups[True])))
        self._rounds = []
        self._stopped = False
        self._losses = 0

    @property
    def status(self):
        if self._stopped:
            return "paused"
        return "verified" if len(self._rounds) == 2 else "pending"

    def review(self, pairs):
        """Host supplies one independently judged batch of (prompt, baseline, candidate, winner)."""
        if self.status != "pending" or len(pairs) != 4:
            raise ValueError("expected four fresh pairs")
        ids = set()
        wins = 0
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
            wins += vote == "candidate"
        self.seen.update(ids)
        self._rounds.append(wins)
        self._stopped = wins < 3
        return self.status

    def feedback(self, liked):
        if self.status != "verified" or type(liked) is not bool:
            raise ValueError("no eligible trial")
        self._losses = 0 if liked else self._losses + 1
        self._stopped = self._losses >= 2

    def instruction(self):
        return (
            f"挑出对方刚说的一处具体细节，像熟人聊天那样接一句，尽量在{self._limit}字内。"
            "别分析对方，别添加经历或代替对方说话。"
        )
