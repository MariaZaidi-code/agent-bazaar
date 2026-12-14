"""U5: saved-workflow validation + invalid-cycle rejection (real backend)."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.main import create_app
from app.services import build_services
from tests.conftest import BrowserTestClient, register_workspace_user


@pytest.fixture()
def client(tmp_path):
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    app = create_app(settings)
    app.state.services = build_services(settings)
    with BrowserTestClient(app) as test_client:
        register_workspace_user(test_client, email="workflow-validate@test.example")
        yield test_client


def _install_agent(client: BrowserTestClient) -> str:
    created = client.post(
        "/api/agents",
        json={"name": "Step Agent", "summary": "s", "instructions": "do it", "capabilities": [], "visibility": "private"},
    )
    assert created.status_code == 200, created.text
    agent_id = created.json()["agent"]["agent_id"]
    assert client.post(f"/api/agents/{agent_id}/publish").status_code == 200
    version_id = client.get(f"/api/agents/{agent_id}").json()["agent"]["version_id"]
    installed = client.post(f"/api/agents/{agent_id}/install", json={"version_id": version_id})
    assert installed.status_code == 200, installed.text
    return installed.json()["installation"]["installation_id"]


def test_validate_saved_workflow_valid(client):
    installation_id = _install_agent(client)
    created = client.post(
        "/api/workflows/graph",
        json={"name": "Valid", "graph": {"nodes": [{"id": "step-1", "installation_id": installation_id, "depends_on": []}]}},
    )
    assert created.status_code == 200, created.text
    workflow_id = created.json()["workflow"]["workflow_id"]
    response = client.post(f"/api/workflows/{workflow_id}/validate")
    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True
    assert body["errors"] == []
    assert body["workflow_id"] == workflow_id


def test_create_rejects_disconnected_orphan_step_422(client):
    installation_id = _install_agent(client)
    graph = {
        "nodes": [
            {"id": "in", "type": "input", "depends_on": []},
            {"id": "out", "type": "output", "depends_on": ["in"]},
            {"id": "orphan", "type": "agent", "installation_id": installation_id, "depends_on": []},
        ]
    }
    response = client.post("/api/workflows/graph", json={"name": "Orphan", "graph": graph})
    assert response.status_code == 422, response.text
    detail = response.json()["detail"]
    errors = detail["errors"] if isinstance(detail, dict) else detail
    text = " ".join(str(item) for item in errors).lower()
    assert "orphan" in text and "not connected" in text


def test_create_rejects_dependency_cycle_422(client):
    installation_id = _install_agent(client)
    graph = {
        "nodes": [
            {"id": "a", "installation_id": installation_id, "depends_on": ["b"]},
            {"id": "b", "installation_id": installation_id, "depends_on": ["a"]},
        ]
    }
    response = client.post("/api/workflows/graph", json={"name": "Cyclic", "graph": graph})
    assert response.status_code == 422
    detail = response.json()["detail"]
    errors = detail["errors"] if isinstance(detail, dict) else detail
    text = " ".join(str(item) for item in errors).lower()
    assert "cycle" in text or "circular" in text


def test_create_rejects_self_dependency_422(client):
    installation_id = _install_agent(client)
    graph = {"nodes": [{"id": "a", "installation_id": installation_id, "depends_on": ["a"]}]}
    response = client.post("/api/workflows/graph", json={"name": "Self", "graph": graph})
    assert response.status_code == 422


def test_create_rejects_missing_dependency_422(client):
    installation_id = _install_agent(client)
    graph = {"nodes": [{"id": "a", "installation_id": installation_id, "depends_on": ["nope"]}]}
    response = client.post("/api/workflows/graph", json={"name": "Missing", "graph": graph})
    assert response.status_code == 422


def test_validate_unknown_workflow_404(client):
    response = client.post("/api/workflows/does-not-exist/validate")
    assert response.status_code == 404
