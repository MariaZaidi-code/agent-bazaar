"""Phase 9 HTTP + JSON-RPC A2A tests."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.routers.a2a import register_a2a_routes


def _client() -> TestClient:
    app = FastAPI(title="t", version="9.9.9")
    register_a2a_routes(app)
    return TestClient(app)


def test_agent_card() -> None:
    c = _client()
    r = c.get("/.well-known/agent-card.json")
    assert r.status_code == 200
    body = r.json()
    assert body["name"] == "AgentBazaar" and body["protocolVersion"] == "1.0"
    assert body["url"] == "/a2a"


def test_jsonrpc_parse_error_and_invalid_request() -> None:
    c = _client()
    assert c.post("/a2a", content="not json", headers={"Content-Type": "application/json"}).json()["error"]["code"] == -32700
    bad = c.post("/a2a", json={"id": 1, "method": "x"})  # missing jsonrpc
    assert bad.json()["error"]["code"] == -32600


def test_jsonrpc_method_not_found() -> None:
    c = _client()
    r = c.post("/a2a", json={"jsonrpc": "2.0", "id": 7, "method": "nope"})
    assert r.json()["error"]["code"] == -32601


def test_jsonrpc_agents_and_message_send_no_fake_success() -> None:
    c = _client()
    r = c.post("/a2a", json={"jsonrpc": "2.0", "id": 1, "method": "agents/list"})
    assert r.json()["result"]["agents"] == []
    # no agents registered -> error, not fake success
    r2 = c.post("/a2a", json={"jsonrpc": "2.0", "id": 2, "method": "message/send", "params": {"capability": "Echo", "recipient": "x"}})
    body = r2.json()
    assert body["jsonrpc"] == "2.0" and "result" in body
    assert body["result"]["kind"] == "error"


def test_rest_agents_list() -> None:
    c = _client()
    r = c.get("/a2a/agents")
    assert r.status_code == 200 and r.json()["agents"] == []
