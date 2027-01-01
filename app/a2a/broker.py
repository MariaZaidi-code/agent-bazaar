"""In-process Broker (Phase 8): routing + pub/sub + history over AgentRegistry."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Awaitable, Callable
from typing import Any

from app.a2a.messages import A2AMessage, A2ATask
from app.agents.agent_registry import AgentRegistry, AgentSpec

Handler = Callable[[A2AMessage], Awaitable[None]] | Callable[[A2AMessage], None]


class Broker:
    def __init__(self, registry: AgentRegistry | None = None) -> None:
        self.registry = registry or AgentRegistry()
        self._subscribers: dict[str, list[Handler]] = defaultdict(list)
        self._history: list[A2AMessage] = []

    # --- agent registration (reuses real AgentRegistry) ---
    def register_agent(self, spec: AgentSpec) -> None:
        self.registry.register(spec)

    def agents(self) -> list[dict[str, Any]]:
        return self.registry.agents()

    def health(self, name: str) -> dict[str, Any]:
        return self.registry.health(name)

    # --- task routing ---
    def route(self, task: A2ATask) -> A2AMessage:
        """Route a task to a named agent; return a result/error A2A message."""
        inbound = A2AMessage(
            kind="task", performative="REQUEST", sender=task.sender, recipient=task.recipient,
            task_id=task.id, conversation_id=task.id, payload=task.payload,
        )
        self._record(inbound)
        target = task.recipient
        if target is None:
            target = self._route_by_capability(task.capability)
        if target is None:
            msg = A2AMessage(
                kind="error", performative="REFUSE", sender="broker", recipient=task.sender, task_id=task.id,
                correlation_id=inbound.id, conversation_id=task.id, in_reply_to=inbound.id,
                payload={"error": f"no agent for capability {task.capability!r}"},
            )
            self._record(msg)
            return msg
        handoff = A2AMessage(
            kind="handoff", performative="REQUEST",
            sender=task.sender, recipient=target, task_id=task.id,
            correlation_id=inbound.id, conversation_id=task.id, in_reply_to=inbound.id,
            protocol="agentbazaar-a2a/fipa-lite-v1",
            payload={"capability": task.capability, "payload": task.payload, "persisted": True, "speech_act": "delegate"},
        )
        self._record(handoff)
        try:
            result = self.registry.run(target, {"capability": task.capability, **task.payload})
            inner = result.get("result") if isinstance(result.get("result"), dict) else {}
            if str(inner.get("status") or "").lower() == "failed":
                # A specialist can return a TaskResult that completed its
                # handler but failed the actual task. That is not a successful
                # collaboration result: surface it as an explicit A2A error so
                # a coordinator never counts a failed handoff as completed.
                msg = A2AMessage(
                    kind="error", performative="FAILURE", sender=target, recipient=task.sender, task_id=task.id,
                    correlation_id=inbound.id, conversation_id=task.id, in_reply_to=inbound.id,
                    payload={
                        "error": str(inner.get("answer") or inner.get("error") or "Specialist task failed."),
                        "result": inner,
                    },
                )
            else:
                msg = A2AMessage(kind="result", performative="INFORM", sender=target, recipient=task.sender, task_id=task.id,
                                 correlation_id=inbound.id, conversation_id=task.id, in_reply_to=inbound.id, payload=result)
        except Exception as exc:  # noqa: BLE001 - boundary; error is explicit, not fake success
            msg = A2AMessage(kind="error", performative="FAILURE", sender=target, recipient=task.sender, task_id=task.id,
                             correlation_id=inbound.id, conversation_id=task.id, in_reply_to=inbound.id, payload={"error": str(exc)})
        self._record(msg)
        return msg

    def _route_by_capability(self, capability: str) -> str | None:
        for agent in self.registry.agents():
            if agent.get("capability") == capability:
                return agent["name"]
        return None

    # --- pub/sub ---
    def subscribe(self, kind: str, handler: Handler) -> None:
        self._subscribers[kind].append(handler)

    async def publish(self, message: A2AMessage) -> None:
        self._record(message)
        for h in list(self._subscribers.get(message.kind, [])):
            res = h(message)
            if hasattr(res, "__await__"):
                await res  # type: ignore[misc]
        for h in list(self._subscribers.get("*", [])):
            res = h(message)
            if hasattr(res, "__await__"):
                await res  # type: ignore[misc]

    def history(self, task_id: str | None = None) -> list[A2AMessage]:
        return [m for m in self._history if task_id is None or m.task_id == task_id]

    def record(self, message: A2AMessage) -> None:
        """Append an externally-built message to history (SDK adapter hook)."""
        self._record(message)

    def _record(self, message: A2AMessage) -> None:
        self._history.append(message)
