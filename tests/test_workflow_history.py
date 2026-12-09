"""U5: workflow run history, run detail, dependency-ordered execution, permission scope.

Execution uses the offline sample-university database (local, deterministic), so a
two-step chain genuinely completes in dependency order.
"""
from __future__ import annotations

from tests.conftest import BrowserTestClient, register_workspace_user

TASK = "How many students are enrolled in the BS Artificial Intelligence program?"


def _install(client: BrowserTestClient) -> str:
    created = client.post(
        "/api/agents",
        json={
            "name": "University step",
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


def _create(client: BrowserTestClient, name: str, nodes: list[dict]) -> str:
    created = client.post("/api/workflows/graph", json={"name": name, "graph": {"nodes": nodes}})
    assert created.status_code == 200, created.text
    return created.json()["workflow"]["workflow_id"]


def test_run_history_lists_executions(api) -> None:
    register_workspace_user(api, "wf-history@test.example")
    installation = _install(api)
    workflow_id = _create(api, "History", [{"id": "s1", "installation_id": installation, "depends_on": []}])

    empty = api.get(f"/api/workflows/{workflow_id}/runs")
    assert empty.status_code == 200
    assert empty.json()["runs"] == []

    ran = api.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run_id = ran.json()["run"]["workflow_run_id"]

    history = api.get(f"/api/workflows/{workflow_id}/runs")
    assert history.status_code == 200
    runs = history.json()["runs"]
    assert len(runs) == 1
    assert runs[0]["workflow_run_id"] == run_id
    assert runs[0]["status"] == "completed"
    assert isinstance(runs[0]["result"]["steps"], list)


def test_multi_step_execution_respects_dependencies(api) -> None:
    register_workspace_user(api, "wf-order@test.example")
    installation = _install(api)
    workflow_id = _create(
        api,
        "Chain",
        [
            {"id": "first", "installation_id": installation, "depends_on": []},
            {"id": "second", "installation_id": installation, "depends_on": ["first"]},
        ],
    )
    ran = api.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    steps = run["steps"]
    assert len(steps) == 2
    assert [step["step_id"] for step in steps] == ["first", "second"]
    assert run["status"] == "completed"
    assert all(step["status"] == "completed" for step in steps)

    detail = api.get(f"/api/workflow-runs/{run['workflow_run_id']}")
    assert detail.status_code == 200
    detail_steps = detail.json()["run"]["result"]["steps"]
    assert [step["step_id"] for step in detail_steps] == ["first", "second"]


def test_run_history_is_permission_scoped(api) -> None:
    register_workspace_user(api, "wf-owner@test.example")
    installation = _install(api)
    workflow_id = _create(api, "Private", [{"id": "s1", "installation_id": installation, "depends_on": []}])
    ran = api.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run_id = ran.json()["run"]["workflow_run_id"]

    api.post("/api/auth/logout")
    register_workspace_user(api, "wf-stranger@test.example")
    other_history = api.get(f"/api/workflows/{workflow_id}/runs")
    assert other_history.status_code == 200
    assert other_history.json()["runs"] == []
    assert api.get(f"/api/workflow-runs/{run_id}").status_code == 404


def test_run_detail_unknown_404(api) -> None:
    register_workspace_user(api, "wf-404@test.example")
    assert api.get("/api/workflow-runs/missing-run").status_code == 404
