"""Phase 8 A2A Broker tests (real AgentRegistry; no mocks of NVIDIA)."""

from __future__ import annotations

import asyncio

from app.a2a import A2AMessage, A2ATask, Broker
from app.agents.agent_registry import AgentSpec


def _boom(_p: dict) -> dict:
    raise ValueError("nope")


def _broker() -> Broker:
    b = Broker()
    b.register_agent(AgentSpec(name="echo", capability="Echo", description="echo", handler=lambda p: {"echo": p}))
    b.register_agent(AgentSpec(name="boom", capability="Boom", description="boom", handler=_boom))
    return b


def test_route_to_capability_and_named_agent() -> None:
    b = _broker()
    res = b.route(A2ATask(capability="Echo", payload={"x": 1}))
    assert res.kind == "result" and res.sender == "echo"
    assert res.payload["result"]["echo"]["x"] == 1
    res2 = b.route(A2ATask(capability="Echo", recipient="echo", payload={}))
    assert res2.kind == "result"


def test_unknown_capability_returns_error_not_fake_success() -> None:
    res = _broker().route(A2ATask(capability="Nope"))
    assert res.kind == "error"


def test_agent_error_is_explicit() -> None:
    res = _broker().route(A2ATask(capability="Boom", recipient="boom"))
    assert res.kind == "error" and "nope" in res.payload["error"]


def test_failed_specialist_task_result_is_an_explicit_a2a_error() -> None:
    b = Broker()
    b.register_agent(
        AgentSpec(
            name="failed-specialist",
            capability="Task",
            description="handler completes but the task failed",
            handler=lambda _payload: {"status": "failed", "answer": "No eligible tool for QueryStructuredData."},
        )
    )
    res = b.route(A2ATask(capability="Task", recipient="failed-specialist"))
    assert res.kind == "error"
    assert "No eligible tool" in res.payload["error"]
    assert res.payload["result"]["status"] == "failed"


def test_pubsub_and_history() -> None:
    b = _broker()
    seen: list[str] = []

    async def handler(m: A2AMessage) -> None:
        seen.append(m.kind)

    def star(m: A2AMessage) -> None:
        seen.append("star-" + m.kind)

    b.subscribe("event", handler)
    b.subscribe("*", star)
    asyncio.run(b.publish(A2AMessage(kind="event", sender="x", payload={})))
    assert "event" in seen and "star-event" in seen
    assert b.history()


def test_agents_list_and_health() -> None:
    b = _broker()
    assert {a["name"] for a in b.agents()} == {"echo", "boom"}
    b.route(A2ATask(capability="Echo", recipient="echo"))
    assert b.health("echo")["calls"] >= 1
