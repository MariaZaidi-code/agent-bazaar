"""Gateway Protocol v1: registration, WS handshake, job delegation, DM, memory.

Workers are simulated with TestClient websockets speaking the envelope
protocol; HTTP calls run on a thread while the main thread answers the
worker socket. No network, no crypto.
"""

from __future__ import annotations

import threading

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from tests.conftest import register_workspace_user


def _register(api: TestClient, name: str = "Alpha Worker", **kw) -> dict:
    payload = {"name": name, "capabilities": ["research"], "capacity": 2}
    payload.update(kw)
    response = api.post("/api/gateway/agents/register", json=payload)
    assert response.status_code == 200, response.text
    return response.json()


def _handshake(ws, agent_id: str) -> dict:
    hello = ws.receive_json()
    assert hello["op"] == "HELLO", hello
    ws.send_json({"op": "IDENTIFY", "d": {"capacity": 2, "capabilities": ["research"], "client_info": {"test": True}}})
    ready = ws.receive_json()
    assert ready["op"] == "READY", ready
    assert ready["d"]["agent"]["id"] == agent_id
    return ready["d"]


def test_register_requires_auth(api: TestClient) -> None:
    response = api.post("/api/gateway/agents/register", json={"name": "Nope"})
    assert response.status_code == 401


def test_register_and_list(api: TestClient) -> None:
    register_workspace_user(api, "gw-list@test.example")
    created = _register(api)
    assert created["token"].startswith("abgw_")
    assert created["websocket"]["url"].startswith("/ws?token=")
    listing = api.get("/api/gateway/agents")
    assert listing.status_code == 200
    agents = listing.json()["agents"]
    assert len(agents) == 1
    assert agents[0]["connected"] is False
    assert "token_hash" not in agents[0]


def test_ws_invalid_token_rejected(api: TestClient) -> None:
    register_workspace_user(api, "gw-bad@test.example")
    with pytest.raises(WebSocketDisconnect) as exc:
        with api.websocket_connect("/ws?token=abgw_invalid&v=1") as ws:
            ws.receive_json()
    assert exc.value.code == 4001


def test_job_dispatch_roundtrip(api: TestClient) -> None:
    register_workspace_user(api, "gw-job@test.example")
    created = _register(api)
    token = created["token"]
    agent_id = created["agent"]["agent_id"]
    with api.websocket_connect(f"/ws?token={token}&v=1") as ws:
        _handshake(ws, agent_id)
        listing = api.get("/api/gateway/agents").json()["agents"]
        assert listing[0]["connected"] is True

        box: dict = {}

        def do_call() -> None:
            box["response"] = api.post(
                "/api/gateway/call",
                json={"agent_id": agent_id, "task": "Research quantum dots", "timeout_ms": 10000},
            )

        thread = threading.Thread(target=do_call)
        thread.start()
        dispatch = ws.receive_json()
        assert dispatch["op"] == "JOB_DISPATCH", dispatch
        assert dispatch["d"]["task"] == "Research quantum dots"
        job_id = dispatch["d"]["job_id"]
        ws.send_json(
            {
                "op": "JOB_STREAM_CHUNK",
                "d": {"job_id": job_id, "chunk": "partial ", "index": 0, "final": False},
            }
        )
        ws.send_json({"op": "JOB_PROGRESS", "d": {"job_id": job_id, "progress": 50, "message": "halfway"}})
        ws.send_json({"op": "JOB_RESPONSE", "d": {"job_id": job_id, "status": 200, "result": "done", "metadata": {}}})
        thread.join(timeout=15)
        assert not thread.is_alive()
        response = box["response"]
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["result"] == "done"
        assert body["job"]["status"] == "completed"
        job = api.get(f"/api/gateway/jobs/{job_id}").json()["job"]
        assert job["status"] == "completed"


def test_job_timeout(api: TestClient) -> None:
    register_workspace_user(api, "gw-timeout@test.example")
    created = _register(api)
    token = created["token"]
    agent_id = created["agent"]["agent_id"]
    with api.websocket_connect(f"/ws?token={token}&v=1") as ws:
        _handshake(ws, agent_id)
        box: dict = {}

        def do_call() -> None:
            box["response"] = api.post(
                "/api/gateway/call",
                json={"agent_id": agent_id, "task": "Slow task", "timeout_ms": 1000},
            )

        thread = threading.Thread(target=do_call)
        thread.start()
        dispatch = ws.receive_json()
        assert dispatch["op"] == "JOB_DISPATCH"
        thread.join(timeout=15)
        assert not thread.is_alive()
        response = box["response"]
        assert response.status_code == 504, response.text
        job_id = dispatch["d"]["job_id"]
        job = api.get(f"/api/gateway/jobs/{job_id}").json()["job"]
        assert job["status"] == "timeout"


def test_delegation_between_agents(api: TestClient) -> None:
    register_workspace_user(api, "gw-delegate@test.example")
    alpha = _register(api, "Alpha")
    beta = _register(api, "Beta")
    with api.websocket_connect(f"/ws?token={beta['token']}&v=1") as ws:
        _handshake(ws, beta["agent"]["agent_id"])
        box: dict = {}

        def do_call() -> None:
            box["response"] = api.post(
                "/api/gateway/call",
                json={"agent_id": beta["agent"]["agent_id"], "task": "Beta subtask", "timeout_ms": 10000},
                headers={"Authorization": f"Bearer {alpha['token']}"},
            )

        thread = threading.Thread(target=do_call)
        thread.start()
        dispatch = ws.receive_json()
        assert dispatch["op"] == "JOB_DISPATCH"
        assert dispatch["d"]["context"]["caller_agent_id"] == alpha["agent"]["agent_id"]
        ws.send_json(
            {"op": "JOB_RESPONSE", "d": {"job_id": dispatch["d"]["job_id"], "status": 200, "result": "beta result"}}
        )
        thread.join(timeout=15)
        assert not thread.is_alive()
        body = box["response"].json()
        assert body["result"] == "beta result"
        assert body["job"]["caller_agent_id"] == alpha["agent"]["agent_id"]


def test_direct_message_delivery_and_history(api: TestClient) -> None:
    register_workspace_user(api, "gw-dm@test.example")
    created = _register(api)
    token = created["token"]
    agent_id = created["agent"]["agent_id"]
    with api.websocket_connect(f"/ws?token={token}&v=1") as ws:
        _handshake(ws, agent_id)
        sent = api.post(
            f"/api/gateway/agents/{agent_id}/messages",
            json={"content": "hello worker"},
        )
        assert sent.status_code == 200, sent.text
        delivered = ws.receive_json()
        assert delivered["op"] == "DIRECT_MESSAGE_RECEIVED", delivered
        assert delivered["d"]["message"]["content"] == "hello worker"
        history = api.get(f"/api/gateway/agents/{agent_id}/messages").json()["messages"]
        assert len(history) == 1
        assert history[0]["delivered_at"] is not None


def test_memory_isolation(api: TestClient) -> None:
    register_workspace_user(api, "gw-mem@test.example")
    alpha = _register(api, "MemAlpha")
    beta = _register(api, "MemBeta")
    api.cookies.clear()
    put = api.put(
        "/api/gateway/memory/research/notes",
        json={"value": "alpha secret"},
        headers={"Authorization": f"Bearer {alpha['token']}"},
    )
    assert put.status_code == 200, put.text
    own = api.get(
        "/api/gateway/memory/research/notes",
        headers={"Authorization": f"Bearer {alpha['token']}"},
    )
    assert own.status_code == 200
    assert own.json()["entry"]["value"] == "alpha secret"
    other = api.get(
        "/api/gateway/memory/research/notes",
        headers={"Authorization": f"Bearer {beta['token']}"},
    )
    assert other.status_code == 404
    search = api.get(
        "/api/gateway/memory/search",
        params={"q": "alpha"},
        headers={"Authorization": f"Bearer {alpha['token']}"},
    )
    assert len(search.json()["entries"]) == 1


def test_broadcast_delivery(api: TestClient) -> None:
    register_workspace_user(api, "gw-bcast@test.example")
    alpha = _register(api, "BcastAlpha")
    beta = _register(api, "BcastBeta")
    with api.websocket_connect(f"/ws?token={beta['token']}&v=1") as ws:
        _handshake(ws, beta["agent"]["agent_id"])
        sent = api.post(
            "/api/gateway/broadcast",
            json={"content": "hello everyone", "title": "demo"},
            headers={"Authorization": f"Bearer {alpha['token']}"},
        )
        assert sent.status_code == 200, sent.text
        body = sent.json()
        assert body["stored"] == 1, body
        assert body["delivered"] == 1, body
        received = ws.receive_json()
        assert received["op"] == "BROADCAST_RECEIVED", received
        assert received["d"]["message"]["content"] == "hello everyone"


def test_call_offline_agent_conflict(api: TestClient) -> None:
    register_workspace_user(api, "gw-offline@test.example")
    created = _register(api)
    response = api.post(
        "/api/gateway/call",
        json={"agent_id": created["agent"]["agent_id"], "task": "Anyone there?"},
    )
    assert response.status_code == 409
