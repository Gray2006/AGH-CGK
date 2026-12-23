"""Unified cognitive event envelope (contract v1.0)."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

EVENT_SCHEMA_VERSION = "1.0"
SUPPORTED_SCHEMA_MAJOR = "1"
PURPOSES = (
    "exploration",
    "execution",
    "update",
    "proactive",
    "rendering",
    "distillation",
)


class ProvenanceStamp(BaseModel):
    """Signer / signature / source hash for an immutable event or artifact."""

    model_config = ConfigDict(extra="allow", frozen=True)

    signer: str = Field(min_length=1)
    signature: str = Field(min_length=1)
    source_hash: str = Field(min_length=1)


class CognitiveEvent(BaseModel):
    """Immutable event envelope. Unknown extra top-level fields are kept for forward compatibility."""

    model_config = ConfigDict(extra="allow", populate_by_name=True, frozen=True)

    event_id: str = Field(min_length=1)
    event_type: str = Field(min_length=1)
    schema_version: str = EVENT_SCHEMA_VERSION
    session_id: str = Field(min_length=1)
    task_id: str = ""
    agent_id: str = Field(min_length=1)
    parent_event_id: str | None = None
    idempotency_key: str = Field(min_length=1)
    created_at: str = Field(min_length=1)
    purpose: str
    payload: dict[str, Any] = Field(default_factory=dict)
    provenance: ProvenanceStamp | None = None

    @field_validator("purpose")
    @classmethod
    def _check_purpose(cls, value: str) -> str:
        if value not in PURPOSES:
            raise ValueError(f"unknown purpose: {value}")
        return value

    @field_validator("schema_version")
    @classmethod
    def _check_schema_major(cls, value: str) -> str:
        if not isinstance(value, str) or value.split(".")[0] != SUPPORTED_SCHEMA_MAJOR:
            raise ValueError(f"unsupported event schema version: {value}")
        return value

    def unsigned_payload(self) -> dict[str, Any]:
        return self.model_dump(mode="json")
