"""Workspace-scoped execution event hub.

Bridges the internal MessageBus (which persists every coordination message to
the trace store) to SSE subscribers. Events are derived only from messages
that actually occurred. A per-workspace ring buffer plus monotonic ids give
reconnecting clients missed-event recovery via the standard SSE
``Last-Event-ID`` header.
"""
from __future__ import annotations

import asyncio
import threading
from collections import deque
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

_current_workspace: ContextVar[str | None] = ContextVar("ab_current_workspace", default=None)


def set_current_workspace(workspace_id: str | None) -> Any:
    return _current_workspace.set(workspace_id)


def reset_current_workspace(token: Any) -> None:
    _current_workspace.reset(token)


def current_workspace() -> str | None:
    return _current_workspace.get()


_KIND_TYPES = {
    "TaskRequest": "task_received",
    "CandidateList": "candidates_presented",
    "VerifyRequest": "verification_requested",
    "VerifyResult": "verification_result",
    "ServiceCall": "tool_invoked",
    "ServiceResult": "tool_result",
    "TrustUpdate": "trust_updated",
    "Feedback": "feedback",
}


def _excerpt(payload: dict[str, Any]) -> str:
    for key in ("content", "message", "task", "body", "summary", "result"):
        value = payload.get(key)
        if value:
            return str(value)[:300]
    if payload.get("candidates"):
        return f"{len(payload['candidates'])} candidate(s) presented"
    if payload.get("subgoal_id"):
        return f"Sub-goal {payload.get('subgoal_id')}"
    return ""


class ExecutionEventHub:
    """Per-workspace replay buffers + live subscriber queues."""

    def __init__(self, buffer_size: int = 500) -> None:
        self._buffer_size = buffer_size
        self._lock = threading.Lock()
        self._seq = 0
        self._buffers: dict[str, deque[dict[str, Any]]] = {}
        self._subscribers: dict[str, set[asyncio.Queue]] = {}

    def publish(self, workspace_id: str, event_type: str, **fields: Any) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            event: dict[str, Any] = {
                "id": self._seq,
                "type": event_type,
                "timestamp": datetime.now(UTC).isoformat(),
                "workspace_id": workspace_id,
                **fields,
            }
            buffer = self._buffers.setdefault(workspace_id, deque(maxlen=self._buffer_size))
            buffer.append(event)
            queues = list(self._subscribers.get(workspace_id, ()))
        for queue in queues:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                pass
        return event

    def publish_from_message(self, message: Any) -> dict[str, Any] | None:
        """Forward a real bus message as an execution event (workspace from context)."""
        workspace_id = current_workspace()
        if not workspace_id:
            return None
        try:
            payload = message.model_dump(mode="json")
        except Exception:
            payload = {}
        kind = str(getattr(message, "kind", "") or payload.get("kind") or "Message")
        task_id = str(
            getattr(message, "task_id", "") or payload.get("task_id") or payload.get("correlation_id") or ""
        )
        return self.publish(
            workspace_id,
            _KIND_TYPES.get(kind, "message"),
            kind=kind,
            task_id=task_id,
            sender=str(getattr(message, "sender", "") or ""),
            recipient=str(getattr(message, "recipient", "") or ""),
            message_id=str(getattr(message, "message_id", "") or payload.get("message_id") or ""),
            excerpt=_excerpt(payload),
        )

    def replay(self, workspace_id: str, last_id: int) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(event) for event in self._buffers.get(workspace_id, ()) if int(event["id"]) > last_id]

    def subscribe(self, workspace_id: str) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=1000)
        with self._lock:
            self._subscribers.setdefault(workspace_id, set()).add(queue)
        return queue

    def unsubscribe(self, workspace_id: str, queue: asyncio.Queue) -> None:
        with self._lock:
            subscribers = self._subscribers.get(workspace_id)
            if subscribers:
                subscribers.discard(queue)
