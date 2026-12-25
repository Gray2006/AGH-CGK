"""QQ adapter (M5, optional): private-chat text only; CGK decides proactive outreach."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class QQMessage:
    message_id: str
    chat_type: str  # private | group | channel
    sender_id: str
    text: str
    reply_to: str | None = None
    message_type: str = "text"  # text | image | audio | file | voice


@dataclass
class MockQQ:
    """In-memory QQ transport mock; only private-chat text is accepted for CGK."""

    inbox: list[QQMessage] = field(default_factory=list)
    outbox: list[QQMessage] = field(default_factory=list)
    handled: list[str] = field(default_factory=list, init=False)

    def receive(self, message: QQMessage) -> bool:
        if message.chat_type != "private":
            return False
        if message.message_type != "text":
            return False
        if not message.text.strip():
            return False
        self.inbox.append(message)
        return True

    def send(
        self, *, message_id: str, sender_id: str, text: str, reply_to: str | None = None, proactive: bool = False
    ) -> QQMessage:
        if proactive and not reply_to:
            raise PermissionError("QQ adapter may not originate proactive outreach; CGK must trigger it")
        msg = QQMessage(message_id=message_id, chat_type="private", sender_id=sender_id, text=text, reply_to=reply_to)
        self.outbox.append(msg)
        return msg

    def snapshot(self) -> dict[str, Any]:
        return {"inbox": len(self.inbox), "outbox": len(self.outbox)}
