"""Real external A2A task execution: responses, errors, timeouts, SSRF, shape."""

from __future__ import annotations

import json

import httpx
import pytest

from app.agents.external_registry import (
    EndpointRejected,
    extract_listing,
    send_a2a_message,
)

PUBLIC = "https://93.184.216.34/agent"  # literal public IP, no DNS


class _Response:
    def __init__(self, status: int = 200, body=None, text: str = "") -> None:
        self.status_code = status
        self._body = body
        if text:
            self.text = text
        elif body is None:
            self.text = ""
        else:
            try:
                self.text = json.dumps(body)
            except (TypeError, ValueError):
                self.text = "not json"

    def json(self):
        if isinstance(self._body, Exception):
            raise ValueError("no json")
        return self._body


class StubClient:
    def __init__(self, response=None, exc: Exception | None = None) -> None:
        self.response = response
        self.exc = exc
        self.calls: list[dict] = []

    def post(self, url, json=None, headers=None, timeout=None):
        self.calls.append({"url": url, "json": json, "timeout": timeout})
        if self.exc:
            raise self.exc
        return self.response

    def close(self):
        pass


# --- send + response shapes --------------------------------------------------


def test_real_a2a_task_response_with_artifacts() -> None:
    result = {
        "kind": "task",
        "id": "task-1",
        "status": {"state": "completed", "message": {"parts": [{"kind": "text", "text": "status msg"}]}},
        "artifacts": [{"parts": [{"kind": "text", "text": "artifact answer"}]}],
    }
    client = StubClient(_Response(200, {"jsonrpc": "2.0", "id": "1", "result": result}))
    out = send_a2a_message(PUBLIC, "hello", client=client)
    assert out["status"] == "completed"
    assert "artifact answer" in out["response"]
    assert "status msg" in out["response"]
    assert out["task_id"] == "task-1"
    assert out["latency_ms"] >= 0
    # request shape
    sent = client.calls[0]["json"]
    assert sent["jsonrpc"] == "2.0" and sent["method"] == "message/send"
    assert sent["params"]["message"]["parts"][0]["text"] == "hello"
    assert client.calls[0]["url"].startswith(PUBLIC)


def test_real_a2a_message_response() -> None:
    result = {"kind": "message", "role": "agent", "parts": [{"kind": "text", "text": "hi there"}]}
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(200, {"result": result})))
    assert out["status"] == "completed"
    assert out["response"] == "hi there"


def test_plain_string_result() -> None:
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(200, {"result": "pong"})))
    assert out["status"] == "completed"
    assert out["response"] == "pong"


def test_jsonrpc_error_is_failed_with_code() -> None:
    err = {"code": -32000, "message": "agent exploded"}
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(200, {"error": err})))
    assert out["status"] == "failed"
    assert out["error"] == "agent exploded"
    assert out["error_code"] == -32000


def test_agent_side_error_result() -> None:
    result = {"kind": "error", "payload": {"error": "no agent for capability"}}
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(200, {"result": result})))
    assert out["status"] == "failed"
    assert "no agent for capability" in out["error"]


def test_agent_task_failure_state() -> None:
    result = {"kind": "task", "id": "t", "status": {"state": "failed"}, "artifacts": []}
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(200, {"result": result})))
    assert out["status"] == "failed"


def test_http_error() -> None:
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(500, None, "server error")))
    assert out["status"] == "error"
    assert "HTTP 500" in out["error"]


def test_malformed_json() -> None:
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(200, ValueError())))
    assert out["status"] == "error"
    assert "not valid JSON" in out["error"]


def test_no_result_and_no_error() -> None:
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(_Response(200, {"jsonrpc": "2.0", "id": 1})))
    assert out["status"] == "error"
    assert "no result" in out["error"]


def test_timeout() -> None:
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(exc=httpx.TimeoutException("slow")), timeout=3)
    assert out["status"] == "timeout"
    assert "3" in out["error"] or "3.0" in out["error"]


def test_transport_error() -> None:
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(exc=httpx.ConnectError("connection refused")))
    assert out["status"] == "error"


def test_connect_time_refusal_is_rejected() -> None:
    out = send_a2a_message(PUBLIC, "hello", client=StubClient(exc=httpx.ConnectError("refused address ::1")))
    assert out["status"] == "rejected"


@pytest.mark.parametrize(
    "url",
    ["http://127.0.0.1/", "http://169.254.169.254/", "ftp://93.184.216.34/", "http://localhost:1/", "not-a-url"],
)
def test_unsafe_endpoint_rejected_without_contacting(url: str) -> None:
    client = StubClient(_Response(200, {"result": "x"}))
    out = send_a2a_message(url, "hello", client=client)
    assert out["status"] == "rejected"
    assert client.calls == []  # never fetched


def test_unsafe_rpc_url_rejected() -> None:
    out = send_a2a_message(PUBLIC, "hello", rpc_url="http://169.254.169.254/", client=StubClient(_Response(200, {})))
    assert out["status"] == "rejected"


def test_empty_message_rejected() -> None:
    out = send_a2a_message(PUBLIC, "   ", client=StubClient(_Response(200, {"result": "x"})))
    assert out["status"] == "rejected"


# --- card endpoint extraction -------------------------------------------------


def test_card_url_same_origin_accepted() -> None:
    listing = extract_listing({"name": "x", "url": PUBLIC + "/a2a", "skills": []}, PUBLIC)
    assert listing["rpc_url"].endswith("/a2a")


def test_card_url_cross_origin_rejected() -> None:
    with pytest.raises(EndpointRejected):
        extract_listing({"name": "x", "url": "https://evil.example.net/a2a"}, PUBLIC)


def test_card_url_private_rejected() -> None:
    with pytest.raises(EndpointRejected):
        extract_listing({"name": "x", "url": PUBLIC.replace("93.184.216.34", "127.0.0.1")}, PUBLIC)


def test_card_url_absent_falls_back_to_registered_endpoint() -> None:
    listing = extract_listing({"name": "x", "skills": []}, PUBLIC)
    assert listing["rpc_url"] == PUBLIC
