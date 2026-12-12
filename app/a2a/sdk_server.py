"""Official A2A Python SDK server mount (integration C) — adapter over Broker.

Mounts the a2a-sdk (Apache-2.0, ``a2aproject/a2a-python``) JSON-RPC transport
and Agent Card discovery at ``/a2a/sdk`` on the existing FastAPI app via the
SDK's own route factories (``create_agent_card_routes`` /
``create_jsonrpc_routes`` / ``add_a2a_routes_to_fastapi``).

Design (adapters, no duplication):
  * ONE registry: ``BrokerAgentExecutor`` delegates every task to the same
    in-process ``Broker`` + ``AgentRegistry`` the legacy Phase-9 transport
    (``app.routers.a2a``) uses. The legacy endpoints are unchanged.
  * ONE history: ``BrokerTaskStore`` implements the SDK ``TaskStore`` ABC over
    per-process storage (the same lifetime as Broker history) and records
    every task transition into Broker history for traceability.
  * Routing: A2A messages carry no recipient field, so an optional
    ``metadata`` object may carry ``{"capability": ..., "recipient": ...}``;
    without it the Broker's capability routing applies (honest error task
    when nothing matches — never a fabricated success).
"""

from __future__ import annotations

import json
import logging
from typing import Any

from google.protobuf.json_format import MessageToDict
from starlette.concurrency import run_in_threadpool

from a2a.helpers import (
    get_data_parts,
    get_message_text,
    new_task_from_user_message,
    new_text_artifact_update_event,
    new_text_status_update_event,
)
from a2a.server.agent_execution import AgentExecutor
from a2a.server.agent_execution.context import RequestContext
from a2a.server.events.event_queue import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    add_a2a_routes_to_fastapi,
    create_agent_card_routes,
    create_jsonrpc_routes,
)
from a2a.server.tasks.task_store import TaskStore
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentInterface,
    AgentSkill,
    ListTasksResponse,
    Task,
    TaskState,
)

from app.a2a.broker import Broker
from app.a2a.messages import A2AMessage, A2ATask
from app.agents.agent_registry import AgentRegistry

__all__ = [
    "SDK_RPC_PATH",
    "SDK_CARD_PATH",
    "BrokerAgentExecutor",
    "BrokerTaskStore",
    "build_agent_card",
    "mount_a2a_sdk_routes",
]

logger = logging.getLogger(__name__)

SDK_RPC_PATH = "/a2a/sdk"
SDK_CARD_PATH = "/a2a/sdk/.well-known/agent-card.json"
PROTOCOL_VERSION = "1.0"


def build_agent_card(broker: Broker, *, url: str = SDK_RPC_PATH, version: str = "1.0") -> AgentCard:
    """Agent Card (protobuf) describing the Broker's registered agents as skills."""
    skills = []
    for agent in broker.agents():
        skills.append(
            AgentSkill(
                id=str(agent.get("name") or ""),
                name=str(agent.get("capability") or agent.get("name") or ""),
                description=str(agent.get("description") or ""),
                tags=[str(agent.get("capability") or "")] if agent.get("capability") else [],
            )
        )
    return AgentCard(
        name="AgentBazaar",
        description=(
            "Ontology-driven evidence-based multi-agent marketplace (NVIDIA-governed "
            "ontology). Tasks are routed by the in-process Broker to registered agents; "
            "pass metadata {capability, recipient} to target a specific agent."
        ),
        version=version,
        supported_interfaces=[
            AgentInterface(url=url, protocol_binding="JSONRPC", protocol_version=PROTOCOL_VERSION)
        ],
        capabilities=AgentCapabilities(streaming=True, push_notifications=False),
        default_input_modes=["application/json", "text/plain"],
        default_output_modes=["application/json", "text/plain"],
        skills=skills,
    )


class BrokerTaskStore(TaskStore):
    """SDK TaskStore ABC over in-process storage + Broker history recording."""

    def __init__(self, broker: Broker) -> None:
        self._broker = broker
        self._tasks: dict[str, Task] = {}

    def _record_task(self, task: Task) -> None:
        try:
            self._broker.record(
                A2AMessage(
                    kind="event",
                    sender="a2a-sdk",
                    recipient=task.id,
                    task_id=task.id,
                    payload={
                        "task_id": task.id,
                        "state": TaskState.Name(task.status.state),
                        "context_id": task.context_id,
                    },
                )
            )
        except Exception:  # noqa: BLE001 - recording must never break task flow
            logger.debug("broker history record failed", exc_info=True)

    async def save(self, task: Task, context: Any) -> None:
        stored = Task()
        stored.CopyFrom(task)
        self._tasks[stored.id] = stored
        self._record_task(stored)

    async def get(self, task_id: str, context: Any) -> Task | None:
        found = self._tasks.get(task_id)
        if found is None:
            return None
        out = Task()
        out.CopyFrom(found)
        return out

    async def list(self, params: Any, context: Any) -> ListTasksResponse:
        tasks = sorted(self._tasks.values(), key=lambda t: t.id)
        wanted_state = getattr(params, "status", 0) or 0
        if wanted_state:
            tasks = [t for t in tasks if t.status.state == wanted_state]
        page_size = int(getattr(params, "page_size", 0) or 0)
        token = str(getattr(params, "page_token", "") or "")
        start = int(token) if token.isdigit() else 0
        page = tasks[start:start + page_size] if page_size > 0 else tasks[start:]
        next_token = str(start + len(page)) if page_size > 0 and start + len(page) < len(tasks) else ""
        out = ListTasksResponse(next_page_token=next_token)
        out.tasks.extend(page)
        return out

    async def delete(self, task_id: str, context: Any) -> None:
        self._tasks.pop(task_id, None)


def _message_metadata(message: Any) -> dict[str, Any]:
    try:
        if message is not None and message.HasField("metadata"):
            data = MessageToDict(message.metadata)
            return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - metadata is optional routing input
        logger.debug("message metadata unreadable", exc_info=True)
    return {}


def _artifact_text(value: Any) -> str:
    if isinstance(value, str):
        return value
    return json.dumps(value, default=str)


class BrokerAgentExecutor(AgentExecutor):
    """Delegates SDK tasks to the existing Broker/AgentRegistry (single registry)."""

    def __init__(self, broker: Broker) -> None:
        self._broker = broker

    async def execute(self, context: RequestContext, event_queue: EventQueue) -> None:
        task = new_task_from_user_message(context.message)
        task.status.state = TaskState.TASK_STATE_WORKING
        await event_queue.enqueue_event(task)

        metadata = _message_metadata(context.message)
        capability = str(metadata.get("capability") or "default")
        recipient = metadata.get("recipient")
        recipient = str(recipient) if recipient else None
        text = get_message_text(context.message)
        payload: dict[str, Any] = {"task": text, "message": text}
        for part in get_data_parts(context.message.parts):
            if isinstance(part, dict):
                payload.update(part)
        a2a_task = A2ATask(
            id=task.id,
            capability=capability,
            payload=payload,
            sender="a2a-sdk",
            recipient=recipient,
        )
        try:
            result = await run_in_threadpool(self._broker.route, a2a_task)
        except Exception as exc:  # noqa: BLE001 - honest failed task, never fake success
            result = A2AMessage(
                kind="error", sender="broker", recipient="a2a-sdk", task_id=task.id,
                payload={"error": str(exc)},
            )

        if result.kind == "result":
            result_payload = result.payload or {}
            handler_value = result_payload.get("result", result_payload)
            await event_queue.enqueue_event(
                new_text_artifact_update_event(
                    task.id, task.context_id, "result",
                    _artifact_text(handler_value),
                    artifact_id=f"{task.id}-result", last_chunk=True,
                )
            )
            done = new_text_status_update_event(
                task.id, task.context_id, TaskState.TASK_STATE_COMPLETED, "Completed."
            )
            await event_queue.enqueue_event(done)
        else:
            error_text = str((result.payload or {}).get("error") or "Agent reported an error.")
            failed = new_text_status_update_event(
                task.id, task.context_id, TaskState.TASK_STATE_FAILED, error_text
            )
            await event_queue.enqueue_event(failed)

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        cancelled = new_text_status_update_event(
            context.task_id, context.context_id, TaskState.TASK_STATE_CANCELED, "Canceled."
        )
        await event_queue.enqueue_event(cancelled)


def _resolve_broker(app: Any) -> Broker:
    """Same broker the legacy transport uses (cached on app.state)."""
    cached = getattr(app.state, "a2a_broker", None)
    if isinstance(cached, Broker):
        return cached
    services = getattr(app.state, "services", None)
    registry = getattr(services, "agents", None) if services is not None else None
    if not isinstance(registry, AgentRegistry):
        registry = None
    broker = Broker(registry)
    app.state.a2a_broker = broker
    return broker


def mount_a2a_sdk_routes(app: Any, broker: Broker | None = None) -> bool:
    """Mount SDK Agent Card + JSON-RPC routes at /a2a/sdk. Returns True on success."""
    resolved = broker or _resolve_broker(app)
    card = build_agent_card(resolved)

    async def _refresh_card(_card: AgentCard) -> AgentCard:
        # The registry is dynamic: serve a card rebuilt from live Broker state
        # on every discovery request instead of the mount-time snapshot.
        return build_agent_card(resolved)

    handler = DefaultRequestHandler(
        agent_executor=BrokerAgentExecutor(resolved),
        task_store=BrokerTaskStore(resolved),
        agent_card=card,
    )
    add_a2a_routes_to_fastapi(
        app,
        agent_card_routes=create_agent_card_routes(card, card_modifier=_refresh_card, card_url=SDK_CARD_PATH),
        jsonrpc_routes=create_jsonrpc_routes(handler, SDK_RPC_PATH),
    )
    app.state.a2a_sdk_handler = handler
    app.state.a2a_sdk_agent_card = card
    logger.info("A2A SDK routes mounted at %s (card at %s)", SDK_RPC_PATH, SDK_CARD_PATH)
    return True
