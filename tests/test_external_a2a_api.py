"""POST /api/external-agents/message — real external A2A task execution."""

from __future__ import annotations

import pytest

from app.agents import external_registry
from tests.conftest import register_workspace_user

PUBLIC = "https://93.184.216.34/agent"

CARD_LISTING = {
    "endpoint": PUBLIC,
    "rpc_url": PUBLIC + "/rpc",
    "name": "Weather Fetcher",
    "summary": "Fetches weather.",
    "provider": "example-org",
    "version": "1.2.0",
    "protocol_version": "1.0",
    "skills": [{"name": "forecast", "description": "Return a forecast."}],
    "capabilities": ["forecast"],
    "card": {"name": "Weather Fetcher", "url": PUBLIC + "/rpc"},
}


def _register_external(api, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="verified", checks=[], listing={**CARD_LISTING, "endpoint": endpoint}
        ),
    )
    response = api.post("/api/external-agents", json={"endpoint": PUBLIC})
    assert response.status_code == 200, response.text


def test_guests_cannot_send(api) -> None:
    assert api.post("/api/external-agents/message", json={"endpoint": PUBLIC, "message": "hi"}).status_code == 401


def test_unsafe_endpoint_rejected(api) -> None:
    register_workspace_user(api, "ssrf@example.test")
    response = api.post("/api/external-agents/message", json={"endpoint": "http://127.0.0.1/", "message": "hi"})
    assert response.status_code == 422


def test_unregistered_endpoint_404(api) -> None:
    register_workspace_user(api, "noreg@example.test")
    response = api.post("/api/external-agents/message", json={"endpoint": PUBLIC, "message": "hi"})
    assert response.status_code == 404


def test_message_validation(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "valid@example.test")
    _register_external(api, monkeypatch)
    assert api.post("/api/external-agents/message", json={"endpoint": PUBLIC, "message": ""}).status_code == 422
    too_long = {"endpoint": PUBLIC, "message": "x", "timeout_seconds": 999}
    assert api.post("/api/external-agents/message", json=too_long).status_code == 422


def test_successful_send_passes_through_response_and_audits(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "send@example.test")
    _register_external(api, monkeypatch)

    received: dict = {}

    def fake_send(endpoint, message, *, rpc_url=None, capability="default", sender="agentbazaar", timeout=15.0, **kw):
        received.update(endpoint=endpoint, message=message, rpc_url=rpc_url, timeout=timeout, capability=capability)
        return {"status": "completed", "response": "forecast for Lahore", "latency_ms": 12, "task_id": "t1"}

    monkeypatch.setattr(external_registry, "send_a2a_message", fake_send)
    response = api.post(
        "/api/external-agents/message", json={"endpoint": PUBLIC, "message": "weather in Lahore", "timeout_seconds": 30}
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["result"]["status"] == "completed"
    assert body["result"]["response"] == "forecast for Lahore"
    assert body["agent"]["name"] == "Weather Fetcher"
    assert received["endpoint"] == PUBLIC
    assert received["message"] == "weather in Lahore"
    assert received["rpc_url"] == PUBLIC + "/rpc"  # from the verified card
    assert received["timeout"] == 30.0
    assert received["capability"] == "forecast"
    audit = api.get("/api/audit").json()["entries"]
    assert any(entry.get("action") == "agent.external_message" for entry in audit)


@pytest.mark.parametrize("status", ["timeout", "failed", "rejected", "error", "canceled"])
def test_honest_failure_statuses_are_returned(api, monkeypatch: pytest.MonkeyPatch, status: str) -> None:
    register_workspace_user(api, f"{status}@example.test")
    _register_external(api, monkeypatch)
    monkeypatch.setattr(
        external_registry,
        "send_a2a_message",
        lambda *a, **kw: {"status": status, "error": "agent said no"},
    )
    response = api.post("/api/external-agents/message", json={"endpoint": PUBLIC, "message": "hello"})
    assert response.status_code == 200  # honest remote failure is a result, not a 500
    assert response.json()["result"]["status"] == status


def test_workspace_isolation(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "owner@example.test")
    _register_external(api, monkeypatch)
    monkeypatch.setattr(
        external_registry, "send_a2a_message", lambda *a, **kw: {"status": "completed", "response": "x"}
    )
    api.post("/api/auth/logout")
    register_workspace_user(api, "stranger@example.test")
    response = api.post("/api/external-agents/message", json={"endpoint": PUBLIC, "message": "hello"})
    assert response.status_code == 404
