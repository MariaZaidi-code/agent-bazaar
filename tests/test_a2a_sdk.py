"""Official A2A Python SDK integration (integration C).

Server: ``app.a2a.sdk_server`` mounts the SDK's Agent Card + JSON-RPC routes
at ``/a2a/sdk`` on the existing FastAPI app; ``BrokerAgentExecutor`` delegates
to the SAME Broker/AgentRegistry as the legacy Phase-9 transport.
Client: ``app.a2a.sdk_client.send_message_sdk`` talks to it over ASGI
transport (in-process, real SDK code both ways). Legacy contracts stay in
test_a2a_http.py / test_a2a_send.py and must keep passing unchanged.
"""
from __future__ import annotations

import httpx
import pytest
from fastapi import FastAPI

from app.a2a.sdk_client import send_message_sdk
from app.a2a.sdk_server import SDK_CARD_PATH, SDK_RPC_PATH, mount_a2a_sdk_routes
from app.agents.agent_registry import AgentSpec
from app.agents.external_registry import send_a2a_message
from app.routers.a2a import register_a2a_routes


def _echo(payload: dict) -> dict:
    return {"echo_task": payload.get("task", ""), "capability": payload.get("capability", "")}


def _boom(payload: dict) -> dict:
    raise ValueError("kaboom from handler")


@pytest.fixture()
def app():
    application = FastAPI(title="t", version="9.9.9")
    register_a2a_routes(application)
    assert mount_a2a_sdk_routes(application) is True
    broker = application.state.a2a_broker
    broker.register_agent(AgentSpec("echo", "echo", "Echo agent", _echo))
    broker.register_agent(AgentSpec("boom", "boom", "Failing agent", _boom))
    return application


def _asgi(application: FastAPI) -> httpx.AsyncClient:
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=application), base_url="http://test"
    )


async def test_guarded_async_http_client_constructs_and_connects():
    """Regression: httpcore renamed AsyncBackend -> AsyncNetworkBackend (abstract);
    the concrete backend is AnyIOBackend. Construction alone passed with the
    abstract base — a real connect attempt must not raise NotImplementedError."""
    from app.a2a.sdk_client import guarded_async_http_client

    client = guarded_async_http_client(5.0)
    try:
        try:
            await client.get("https://93.184.216.34/")
        except NotImplementedError as exc:  # pragma: no cover - the bug being guarded
            pytest.fail(f"abstract backend used: {exc}")
        except Exception:
            pass  # any transport outcome (200 or ConnectError) proves a concrete backend
    finally:
        await client.aclose()


async def test_sdk_card_discovery(app):
    async with _asgi(app) as client:
        response = await client.get(SDK_CARD_PATH)
    assert response.status_code == 200, response.text
    card = response.json()
    assert card["name"] == "AgentBazaar"
    skill_ids = {skill.get("id") for skill in card.get("skills", [])}
    assert {"echo", "boom"} <= skill_ids


async def test_sdk_send_completes_with_artifact(app):
    async with _asgi(app) as client:
        out = await send_message_sdk(
            "http://test" + SDK_RPC_PATH, "hello a2a", recipient="echo", http_client=client
        )
    assert out["status"] == "completed", out
    assert "hello a2a" in out["response"]
    assert out["task_id"]


async def test_sdk_send_routes_by_capability(app):
    async with _asgi(app) as client:
        out = await send_message_sdk(
            "http://test" + SDK_RPC_PATH, "by capability", capability="echo", http_client=client
        )
    assert out["status"] == "completed", out
    assert "by capability" in out["response"]


async def test_sdk_send_unknown_capability_fails_honestly(app):
    async with _asgi(app) as client:
        out = await send_message_sdk(
            "http://test" + SDK_RPC_PATH, "anyone?", capability="no-such-capability", http_client=client
        )
    assert out["status"] == "failed", out
    assert "no agent" in out["error"]


async def test_sdk_send_handler_error_is_failed_task(app):
    async with _asgi(app) as client:
        out = await send_message_sdk(
            "http://test" + SDK_RPC_PATH, "explode", recipient="boom", http_client=client
        )
    assert out["status"] == "failed", out
    assert "kaboom" in out["error"]


async def test_sdk_tasks_get_returns_artifact(app):
    async with _asgi(app) as client:
        out = await send_message_sdk(
            "http://test" + SDK_RPC_PATH, "fetch me later", recipient="echo", http_client=client
        )
        assert out["status"] == "completed", out
        response = await client.post(
            SDK_RPC_PATH,
            json={"jsonrpc": "2.0", "id": 1, "method": "GetTask", "params": {"id": out["task_id"]}},
        )
    assert response.status_code == 200, response.text
    task = response.json()["result"]
    assert task["id"] == out["task_id"]
    assert "COMPLETED" in str(task.get("status", {}).get("state", ""))
    artifact_text = str(task.get("artifacts", []))
    assert "fetch me later" in artifact_text


async def test_sdk_and_legacy_share_one_broker(app):
    async with _asgi(app) as client:
        out = await send_message_sdk(
            "http://test" + SDK_RPC_PATH, "shared history", recipient="echo", http_client=client
        )
        assert out["status"] == "completed", out
        legacy_agents = await client.get("/a2a/agents")
        legacy_card = await client.get("/.well-known/agent-card.json")
    assert legacy_agents.status_code == 200
    names = {agent["name"] for agent in legacy_agents.json()["agents"]}
    assert {"echo", "boom"} <= names
    # Legacy card contract untouched.
    assert legacy_card.json()["protocolVersion"] == "1.0"
    broker = app.state.a2a_broker
    assert any(m.sender == "a2a-sdk" for m in broker.history()), "SDK transitions must land in Broker history"
    assert any(m.task_id == out["task_id"] for m in broker.history(out["task_id"]))


async def test_sdk_client_empty_message_rejected(app):
    async with _asgi(app) as client:
        out = await send_message_sdk("http://test" + SDK_RPC_PATH, "   ", http_client=client)
    assert out["status"] == "rejected"


async def test_send_a2a_message_loop_running_uses_sync_stub_path(app):
    """Inside a running loop the sync wrapper must not call asyncio.run."""
    class _Resp:
        status_code = 200
        text = "{}"

        def json(self):
            return {"jsonrpc": "2.0", "id": "1", "result": {"kind": "message", "role": "agent", "parts": [{"kind": "text", "text": "sync hi"}]}}

    class _Stub:
        def post(self, url, json=None, headers=None, timeout=None):
            return _Resp()

        def close(self):
            pass

    out = send_a2a_message("https://93.184.216.34/agent", "hello", client=_Stub())
    assert out["status"] == "completed" and out["response"] == "sync hi"


def test_send_a2a_message_production_path_uses_sdk_client(monkeypatch):
    """client=None (production) delegates to the SDK client implementation."""
    seen = {}

    async def fake_send(endpoint, message, **kwargs):
        seen["endpoint"] = endpoint
        seen["message"] = message
        seen["kwargs"] = kwargs
        return {"status": "completed", "response": "via sdk", "task_id": "t-1", "latency_ms": 1}

    import app.a2a.sdk_client as sdk_client_module

    monkeypatch.setattr(sdk_client_module, "send_message_sdk", fake_send)
    out = send_a2a_message("https://93.184.216.34/agent", "hello sdk", capability="plan")
    assert out["status"] == "completed" and out["response"] == "via sdk"
    assert seen["message"] == "hello sdk"
    assert seen["kwargs"]["capability"] == "plan"
