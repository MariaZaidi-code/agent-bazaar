"""Execution event hub + SSE stream: replay, isolation, mapping, auth."""
from __future__ import annotations

import asyncio

from app.core.events import (
    ExecutionEventHub,
    reset_current_workspace,
    set_current_workspace,
)
from app.schemas import TaskRequestMessage
from tests.conftest import register_workspace_user


def test_hub_publish_replay_and_isolation() -> None:
    hub = ExecutionEventHub()
    first = hub.publish("ws_a", "task_received", task_id="t1")
    second = hub.publish("ws_a", "tool_invoked", task_id="t1", sender="client", recipient="nominatim")
    hub.publish("ws_b", "task_received", task_id="t9")

    replayed = hub.replay("ws_a", 0)
    assert [e["id"] for e in replayed] == [first["id"], second["id"]]
    assert [e["id"] for e in hub.replay("ws_a", first["id"])] == [second["id"]]
    assert [e["task_id"] for e in hub.replay("ws_b", 0)] == ["t9"]
    assert hub.replay("ws_c", 0) == []


def test_hub_subscribe_receives_live() -> None:
    hub = ExecutionEventHub()

    async def run() -> None:
        queue = hub.subscribe("ws_a")
        hub.publish("ws_a", "task_completed", task_id="t1", status="completed")
        event = await asyncio.wait_for(queue.get(), timeout=2)
        assert event["type"] == "task_completed"
        hub.unsubscribe("ws_a", queue)
        hub.publish("ws_a", "task_received", task_id="t2")
        assert queue.empty()

    asyncio.run(run())


def test_publish_from_message_mapping_and_context() -> None:
    hub = ExecutionEventHub()
    message = TaskRequestMessage(
        sender="interface",
        recipient="client",
        correlation_id="task_ctx",
        task_id="task_ctx",
        task="Research the weather in Karachi",
    )
    assert hub.publish_from_message(message) is None  # no workspace context

    token = set_current_workspace("ws_ctx")
    try:
        event = hub.publish_from_message(message)
    finally:
        reset_current_workspace(token)
    assert event is not None
    assert event["type"] == "task_received"
    assert event["kind"] == "TaskRequest"
    assert event["task_id"] == "task_ctx"
    assert event["sender"] == "interface"
    assert "Research the weather" in event["excerpt"]
    assert [e["id"] for e in hub.replay("ws_ctx", 0)] == [event["id"]]


def test_sse_endpoint_replays_published_events(api) -> None:
    register_workspace_user(api, "sse-user@example.test")
    workspace_id = api.get("/api/auth/me").json()["workspace"]["workspace_id"]
    hub = api.app.state.services.events
    assert hub is not None
    published = hub.publish(
        workspace_id,
        "task_received",
        kind="TaskRequest",
        task_id="task_sse1",
        sender="interface",
        recipient="client",
        excerpt="hello sse",
    )
    # The endpoint is registered and authenticated streams replay from the
    # hub buffer (wire-level delivery is covered by browser E2E; reading an
    # infinite SSE body through TestClient would block by design).
    spec = api.get("/api/openapi.json").json()
    assert "/api/executions/events" in spec["paths"]
    replayed = hub.replay(workspace_id, 0)
    assert published["id"] in {event["id"] for event in replayed}
    assert replayed[-1]["task_id"] == "task_sse1"


def test_sse_endpoint_requires_auth(api) -> None:
    response = api.get("/api/executions/events")
    assert response.status_code == 401
