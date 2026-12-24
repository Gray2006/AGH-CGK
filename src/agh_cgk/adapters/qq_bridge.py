"""Real-ish QQ bridge skeleton: private text messages routed through CGK governance.

Uses the existing MockQQ transport; a real QQ transport only needs the same
receive/send surface. Proactive messages must come from a CGK proactive event
and be sent as replies; the QQ side never originates outreach.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..adapters.qq import MockQQ, QQMessage


@dataclass
class QQBridge:
    ctx: Any
    relation: Any
    transport: MockQQ = field(default_factory=MockQQ)
    _seen: set[str] = field(default_factory=set, init=False, repr=False)

    def receive(self, message: QQMessage) -> dict[str, Any]:
        if not self.transport.receive(message):
            return {"handled": False, "reason": "not_private_text"}
        if message.message_id in self._seen:
            return {"handled": False, "reason": "duplicate"}
        self._seen.add(message.message_id)
        # Audit the inbound message as a framework invocation (no content stored).
        self.ctx.emit(
            "framework.invoked",
            {
                "framework": "qq",
                "entrypoint": "receive",
                "tool_name": "chat",
                "idempotency_key": message.message_id,
            },
            purpose="execution",
            idempotency_key=f"qq:{message.message_id}:invoke",
        )
        return {"handled": True, "sender_id": message.sender_id, "text": message.text}

    def reply(self, message: QQMessage, *, response_id: str, text: str) -> QQMessage:
        rendered = self.relation.render(
            semantic_content=text, emotion_label="neutral", style="concise", response_id=response_id
        )
        return self.transport.send(
            message_id=f"reply-{response_id}",
            sender_id=message.sender_id,
            text=rendered["text"],
            reply_to=message.message_id,
        )

    def proactive_from_decision(self, decision: dict[str, Any], *, sender_id: str, text: str) -> QQMessage | None:
        """Only a CGK proactive decision with decision=sent may reach QQ."""
        if decision.get("decision") != "sent":
            return None
        return self.transport.send(
            message_id=f"proactive-{decision.get('trigger_id', 'x')}",
            sender_id=sender_id,
            text=text,
            reply_to="cgk-proactive",
            proactive=True,
        )
