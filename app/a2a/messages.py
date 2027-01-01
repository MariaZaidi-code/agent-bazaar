"""A2A message + task models (Phase 8). No app.schemas changes."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field


class A2AArtifact(BaseModel):
    name: str
    mime_type: str = "application/json"
    data: Any = None
    uri: str | None = None


class A2AMessage(BaseModel):
    """A2A message with lightweight FIPA-ACL style performative metadata.

    `performative` maps to common speech-act/FIPA labels (REQUEST, INFORM,
    AGREE/REFUSE, FAILURE, PROPOSE, etc.) while `kind` preserves existing
    internal routing semantics.
    """

    id: str = Field(default_factory=lambda: uuid4().hex)
    kind: str  # "task" | "event" | "result" | "error" | "handoff"
    performative: str = "INFORM"  # FIPA-ACL/speech-act label
    protocol: str = "agentbazaar-a2a/fipa-lite-v1"
    ontology: str = "agentbazaar.capability"
    language: str = "json"
    conversation_id: str | None = None
    in_reply_to: str | None = None
    sender: str
    recipient: str | None = None
    task_id: str | None = None
    correlation_id: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class A2ATask(BaseModel):
    id: str = Field(default_factory=lambda: uuid4().hex)
    capability: str
    payload: dict[str, Any] = Field(default_factory=dict)
    sender: str = "client"
    recipient: str | None = None
