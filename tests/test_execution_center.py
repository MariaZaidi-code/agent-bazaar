"""U6: Execution Center backend contracts — filters, totals, messages, scoping.

Covers the exact query parameters the Execution Center view sends to
GET /api/tasks/recent (status, capability, date_from, date_to, limit, offset)
plus GET /api/tasks/{id}/messages (timeline + correlation ids).
"""
from __future__ import annotations

from tests.conftest import register_workspace_user

TASK = "What is the temperature in Lahore tomorrow, and what is 200 USD in PKR?"


def _run_task(api) -> dict:
    response = api.post("/api/tasks", json={"task": TASK})
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "completed"
    return result


def test_recent_supports_every_filter_the_view_sends(api) -> None:
    register_workspace_user(api, "exec-filters@test.example")
    result = _run_task(api)

    page = api.get("/api/tasks/recent", params={"limit": 100}).json()
    assert page["total"] >= 1
    assert len(page["tasks"]) <= 100
    row = next(item for item in page["tasks"] if item["task_id"] == result["task_id"])
    # task_summary fields the table and stats render
    assert row["status"] == "completed"
    assert row["task"] == TASK
    assert isinstance(row["capabilities"], list)
    assert isinstance(row["tools"], list)
    assert row["duration_ms"] >= 0
    assert row["created_at"]

    # status filter
    completed = api.get("/api/tasks/recent", params={"status": "completed"}).json()
    assert all(item["status"] == "completed" for item in completed["tasks"])
    failed_ids = {item["task_id"] for item in api.get("/api/tasks/recent", params={"status": "failed"}).json()["tasks"]}
    assert result["task_id"] not in failed_ids

    # capability filter: a capability the run used keeps it, a bogus one drops it
    capability = row["capabilities"][0] if row["capabilities"] else row["tools"][0]
    matching = api.get("/api/tasks/recent", params={"capability": capability}).json()
    assert result["task_id"] in {item["task_id"] for item in matching["tasks"]}
    bogus = api.get("/api/tasks/recent", params={"capability": "no-such-capability-xyz"}).json()
    assert result["task_id"] not in {item["task_id"] for item in bogus["tasks"]}

    # date filters (created_at is today, so yesterday includes and tomorrow excludes)
    today = row["created_at"][:10]
    assert result["task_id"] in {
        item["task_id"] for item in api.get("/api/tasks/recent", params={"date_from": "2000-01-01"}).json()["tasks"]
    }
    assert result["task_id"] not in {
        item["task_id"] for item in api.get("/api/tasks/recent", params={"date_to": "2000-01-01"}).json()["tasks"]
    }
    assert result["task_id"] in {
        item["task_id"] for item in api.get("/api/tasks/recent", params={"date_from": today}).json()["tasks"]
    }

    # pagination shape
    limited = api.get("/api/tasks/recent", params={"limit": 1}).json()
    assert len(limited["tasks"]) == 1
    assert limited["limit"] == 1
    past_end = api.get("/api/tasks/recent", params={"limit": 1, "offset": page["total"]}).json()
    assert past_end["tasks"] == []


def test_task_detail_and_messages_expose_timeline_and_correlation(api) -> None:
    register_workspace_user(api, "exec-detail@test.example")
    result = _run_task(api)
    task_id = result["task_id"]

    detail = api.get(f"/api/tasks/{task_id}")
    assert detail.status_code == 200
    payload = detail.json()
    assert payload["answer"]
    assert isinstance(payload["trace"], list) and payload["trace"], "trace must be real recorded events"
    for event in payload["trace"]:
        assert event["event_type"] and event["summary"]
        assert isinstance(event["data"], dict)

    messages = api.get(f"/api/tasks/{task_id}/messages")
    assert messages.status_code == 200
    items = messages.json()["messages"]
    assert isinstance(items, list)
    for message in items:
        assert message["kind"]
        assert "correlation_id" in message
        assert "timestamp" in message


def test_execution_records_are_permission_scoped(api) -> None:
    register_workspace_user(api, "exec-owner@test.example")
    result = _run_task(api)
    task_id = result["task_id"]

    api.post("/api/auth/logout")
    register_workspace_user(api, "exec-stranger@test.example")
    assert api.get(f"/api/tasks/{task_id}").status_code == 404
    assert api.get(f"/api/tasks/{task_id}/messages").status_code == 404
    recent = api.get("/api/tasks/recent").json()
    assert task_id not in {item["task_id"] for item in recent["tasks"]}
