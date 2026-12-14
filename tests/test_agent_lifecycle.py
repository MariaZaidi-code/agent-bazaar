from __future__ import annotations

from tests.conftest import register_workspace_user


def test_agent_create_publish_install_and_scope(api) -> None:
    register_workspace_user(api, "builder@example.test")
    created = api.post(
        "/api/agents",
        json={
            "name": "Weather explainer",
            "summary": "Gets a local forecast and explains it in plain language.",
            "instructions": "Use the forecast capability and summarize the useful details.",
            "category": "research",
            "visibility": "public",
            "capabilities": ["open-meteo-forecast"],
        },
    )
    assert created.status_code == 200, created.text
    agent = created.json()["agent"]
    assert agent["version_status"] == "draft"
    assert agent["capabilities"] == ["open-meteo-forecast"]

    published = api.post(f"/api/agents/{agent['agent_id']}/publish")
    assert published.status_code == 200
    assert published.json()["agent"]["version_status"] == "published"
    assert any(item["agent_id"] == agent["agent_id"] for item in api.get("/api/marketplace/agents").json()["agents"])

    installation = api.post(
        f"/api/agents/{agent['agent_id']}/install", json={"version_id": agent["version_id"]}
    )
    assert installation.status_code == 200, installation.text
    installation_id = installation.json()["installation"]["installation_id"]
    assert api.get("/api/installations").json()["installations"][0]["installation_id"] == installation_id

    run = api.post(f"/api/installations/{installation_id}/runs", json={"task": "Get the weather forecast for Paris"})
    assert run.status_code == 200, run.text
    assert run.json()["run"]["task_id"]

    pause = api.patch(f"/api/installations/{installation_id}", json={"enabled": False})
    assert pause.status_code == 200
    rejected = api.post(f"/api/installations/{installation_id}/runs", json={"task": "Get the weather forecast for Paris"})
    assert rejected.status_code == 404


def test_installation_run_plans_from_user_request_only(api) -> None:
    register_workspace_user(api, "scout@example.test")
    created = api.post(
        "/api/agents",
        json={
            "name": "City scout",
            "summary": "Reports weather for named cities.",
            "instructions": "Report the forecast for a city provided by the user.",
            "category": "weather",
            "visibility": "private",
            "capabilities": ["open-meteo-forecast", "nominatim-geocode"],
        },
    )
    assert created.status_code == 200, created.text
    agent = created.json()["agent"]
    assert api.post(f"/api/agents/{agent['agent_id']}/publish").status_code == 200
    installation = api.post(
        f"/api/agents/{agent['agent_id']}/install", json={"version_id": agent["version_id"]}
    )
    assert installation.status_code == 200, installation.text
    installation_id = installation.json()["installation"]["installation_id"]

    run = api.post(
        f"/api/installations/{installation_id}/runs",
        json={"task": "What is the weather forecast for Lahore tomorrow?"},
    )
    assert run.status_code == 200, run.text
    result = run.json()["run"]
    assert result["task"] == "What is the weather forecast for Lahore tomorrow?"
    assert "Lahore" in result["answer"], result["answer"]
    assert "named cities" not in result["answer"]


def test_private_agent_is_not_visible_to_another_user(api) -> None:
    register_workspace_user(api, "first@example.test")
    created = api.post(
        "/api/agents",
        json={"name": "Private helper", "summary": "Private purpose", "instructions": "Be helpful", "capabilities": []},
    )
    agent_id = created.json()["agent"]["agent_id"]
    api.post("/api/auth/logout")
    register_workspace_user(api, "second@example.test")
    assert api.get(f"/api/agents/{agent_id}").status_code == 404


def test_private_published_agent_cannot_be_installed_by_another_user(api) -> None:
    register_workspace_user(api, "owner@example.test")
    created = api.post(
        "/api/agents",
        json={
            "name": "Private published helper",
            "summary": "Only the owner should be able to install this.",
            "instructions": "Be helpful.",
            "visibility": "private",
            "capabilities": [],
        },
    ).json()["agent"]
    published = api.post(f"/api/agents/{created['agent_id']}/publish")
    assert published.status_code == 200, published.text
    version_id = published.json()["agent"]["version_id"]

    # The owner can still install their own published private agent.
    own = api.post(f"/api/agents/{created['agent_id']}/install", json={"version_id": version_id})
    assert own.status_code == 200, own.text

    api.post("/api/auth/logout")
    register_workspace_user(api, "intruder@example.test")
    blocked = api.post(f"/api/agents/{created['agent_id']}/install", json={"version_id": version_id})
    assert blocked.status_code == 404


def test_workflow_graph_validates_runs_and_persists(api) -> None:
    register_workspace_user(api, "workflow@example.test")
    created = api.post(
        "/api/agents",
        json={"name": "Weather step", "summary": "Get local weather", "instructions": "Summarize weather", "capabilities": ["open-meteo-forecast"]},
    ).json()["agent"]
    published = api.post(f"/api/agents/{created['agent_id']}/publish").json()["agent"]
    installation = api.post(
        f"/api/agents/{created['agent_id']}/install", json={"version_id": published["version_id"]}
    ).json()["installation"]
    invalid = api.post(
        "/api/workflows/graph",
        json={"name": "Loop", "graph": {"nodes": [{"id": "a", "installation_id": installation["installation_id"], "depends_on": ["b"]}, {"id": "b", "installation_id": installation["installation_id"], "depends_on": ["a"]}]}},
    )
    assert invalid.status_code == 422
    saved = api.post(
        "/api/workflows/graph",
        json={"name": "One step forecast", "graph": {"nodes": [{"id": "weather", "installation_id": installation["installation_id"], "depends_on": []}]}},
    )
    assert saved.status_code == 200, saved.text
    workflow = saved.json()["workflow"]
    ran = api.post(f"/api/workflows/{workflow['workflow_id']}/runs", json={"input": "Get the weather forecast for Paris"})
    assert ran.status_code == 200, ran.text
    workflow_run = ran.json()["run"]
    assert workflow_run["workflow_run_id"]
    persisted = api.get(f"/api/workflow-runs/{workflow_run['workflow_run_id']}")
    assert persisted.status_code == 200
    assert persisted.json()["run"]["result"]["steps"][0]["task_id"]
