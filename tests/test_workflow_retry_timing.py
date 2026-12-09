"""Workflow step-level timing + bounded retry policy (no contract removals)."""

from __future__ import annotations

import pytest

from app.schemas import TaskResult, TaskStatus
from tests.conftest import register_workspace_user

TASK = "How many students are enrolled in the BS Artificial Intelligence program?"


def _install(client) -> str:
    created = client.post(
        "/api/agents",
        json={
            "name": "Retry step",
            "summary": "Answer from the university database",
            "instructions": "Query the read-only university database.",
            "capabilities": ["university-sql"],
            "visibility": "private",
        },
    )
    assert created.status_code == 200, created.text
    agent_id = created.json()["agent"]["agent_id"]
    assert client.post(f"/api/agents/{agent_id}/publish").status_code == 200
    version_id = client.get(f"/api/agents/{agent_id}").json()["agent"]["version_id"]
    installed = client.post(f"/api/agents/{agent_id}/install", json={"version_id": version_id})
    assert installed.status_code == 200, installed.text
    return installed.json()["installation"]["installation_id"]


def _create(client, name: str, nodes: list[dict]) -> str:
    created = client.post("/api/workflows/graph", json={"name": name, "graph": {"nodes": nodes}})
    assert created.status_code == 200, created.text
    return created.json()["workflow"]["workflow_id"]


def test_step_timing_and_retry_on_failed_result(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "retry@test.example")
    installation = _install(api)
    workflow_id = _create(api, "Retry", [{"id": "s1", "installation_id": installation, "depends_on": [], "retries": 2}])

    calls = {"n": 0}

    async def fake_run(prompt, allowed_tool_ids=None):
        calls["n"] += 1
        if calls["n"] == 1:
            return TaskResult(task_id="t1", task="x", status=TaskStatus.failed, error="boom")
        return TaskResult(task_id="t2", task="x", status=TaskStatus.completed, answer="ok")

    monkeypatch.setattr(api.app.state.services.client, "run", fake_run)

    ran = api.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    assert run["status"] == "completed"
    assert calls["n"] == 2  # one retry was needed and used
    step = run["steps"][0]
    assert step["attempts"] == 2
    assert step["max_attempts"] == 3
    assert step["retries"] == 2
    assert step["duration_ms"] >= 0
    assert step["started_at"] and step["finished_at"]
    assert run["total_duration_ms"] >= 0
    # step-level result inspection still available
    assert step["answer"] == "ok"


def test_retry_policy_is_bounded(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "bound@test.example")
    installation = _install(api)
    workflow_id = _create(
        api, "Bound", [{"id": "s1", "installation_id": installation, "depends_on": [], "retries": 99}]
    )

    calls = {"n": 0}

    async def fake_run(prompt, allowed_tool_ids=None):
        calls["n"] += 1
        return TaskResult(task_id="t", task="x", status=TaskStatus.completed, answer="ok")

    monkeypatch.setattr(api.app.state.services.client, "run", fake_run)
    ran = api.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    step = ran.json()["run"]["steps"][0]
    assert step["retries"] == 3  # clamped to the documented maximum
    assert step["max_attempts"] == 4


def test_no_retry_records_single_attempt(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "single@test.example")
    installation = _install(api)
    workflow_id = _create(api, "Single", [{"id": "s1", "installation_id": installation, "depends_on": []}])

    async def fake_run(prompt, allowed_tool_ids=None):
        return TaskResult(task_id="t", task="x", status=TaskStatus.failed, error="nope")

    monkeypatch.setattr(api.app.state.services.client, "run", fake_run)
    ran = api.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    step = run["steps"][0]
    assert step["attempts"] == 1
    assert step["max_attempts"] == 1
    assert run["status"] == "failed"


def test_invalid_retry_value_is_tolerated(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "invalid@test.example")
    installation = _install(api)
    workflow_id = _create(
        api, "Invalid", [{"id": "s1", "installation_id": installation, "depends_on": [], "retries": "banana"}]
    )

    async def fake_run(prompt, allowed_tool_ids=None):
        return TaskResult(task_id="t", task="x", status=TaskStatus.completed, answer="ok")

    monkeypatch.setattr(api.app.state.services.client, "run", fake_run)
    ran = api.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    step = ran.json()["run"]["steps"][0]
    assert step["retries"] == 0
    assert step["max_attempts"] == 1
