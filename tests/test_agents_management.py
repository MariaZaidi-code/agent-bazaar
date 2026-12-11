"""My Agents management: edit/versioning, readiness, runs/messages, archive/restore, config."""
from __future__ import annotations

from tests.conftest import register_workspace_user


def _create_agent(api, name="Manageable helper") -> dict:
    created = api.post(
        "/api/agents",
        json={
            "name": name,
            "summary": "Answers weather questions from connected services.",
            "instructions": "Resolve the location first, then fetch the forecast.",
            "category": "research",
            "visibility": "private",
            "capabilities": ["open-meteo-forecast"],
        },
    )
    assert created.status_code == 200, created.text
    return created.json()["agent"]


def _publish_install(api, agent: dict) -> str:
    published = api.post(f"/api/agents/{agent['agent_id']}/publish")
    assert published.status_code == 200, published.text
    version_id = published.json()["agent"]["version_id"]
    installation = api.post(
        f"/api/agents/{agent['agent_id']}/install", json={"version_id": version_id}
    )
    assert installation.status_code == 200, installation.text
    return installation.json()["installation"]["installation_id"]


def test_update_agent_metadata_and_versioning(api) -> None:
    register_workspace_user(api, "editor@example.test")
    agent = _create_agent(api)
    agent_id = agent["agent_id"]

    renamed = api.patch(f"/api/agents/{agent_id}", json={"summary": "Updated purpose statement."})
    assert renamed.status_code == 200, renamed.text
    body = renamed.json()["agent"]
    assert body["summary"] == "Updated purpose statement."
    assert body["version"] == 1  # metadata-only edit does not mint a version

    rejected = api.patch(f"/api/agents/{agent_id}", json={"capabilities": ["no-such-tool"]})
    assert rejected.status_code == 422

    revised = api.patch(
        f"/api/agents/{agent_id}",
        json={
            "instructions": "Geocode first, then forecast, then summarize.",
            "capabilities": ["nominatim-geocode", "open-meteo-forecast"],
        },
    )
    assert revised.status_code == 200, revised.text
    body = revised.json()["agent"]
    assert body["version"] == 2
    assert body["version_status"] == "draft"
    assert body["capabilities"] == ["nominatim-geocode", "open-meteo-forecast"]


def test_readiness_reflects_lifecycle(api) -> None:
    register_workspace_user(api, "ready@example.test")
    agent = _create_agent(api)
    agent_id = agent["agent_id"]

    draft = api.get(f"/api/agents/{agent_id}/readiness")
    assert draft.status_code == 200, draft.text
    payload = draft.json()
    assert payload["ready"] is True  # warnings only: not published/installed yet
    codes = {issue["code"] for issue in payload["issues"]}
    assert {"not_published", "not_installed"} <= codes
    assert payload["checks"]["published"] is False

    installation_id = _publish_install(api, agent)
    ready = api.get(f"/api/agents/{agent_id}/readiness").json()
    assert ready["checks"]["published"] is True
    assert ready["checks"]["installed"] is True
    assert ready["checks"]["enabled"] is True
    assert "not_published" not in {issue["code"] for issue in ready["issues"]}

    paused = api.patch(f"/api/installations/{installation_id}", json={"enabled": False})
    assert paused.status_code == 200
    disabled = api.get(f"/api/agents/{agent_id}/readiness").json()
    assert "installation_disabled" in {issue["code"] for issue in disabled["issues"]}


def test_readiness_flags_unresolved_capabilities(api) -> None:
    register_workspace_user(api, "broken@example.test")
    agent = _create_agent(api)
    platform = api.app.state.services.platform
    import json as _json

    with platform._lock:
        platform._connection.execute(
            "UPDATE agent_versions SET capabilities_json = ? WHERE agent_id = ?",
            (_json.dumps(["ghost-tool"]), agent["agent_id"]),
        )
        platform._connection.commit()
    payload = api.get(f"/api/agents/{agent['agent_id']}/readiness").json()
    assert payload["ready"] is False
    assert "unresolved_capabilities" in {issue["code"] for issue in payload["issues"]}
    assert payload["checks"]["capabilities_unresolved"] == ["ghost-tool"]


def test_archive_hides_agent_preserves_history_and_restores(api) -> None:
    register_workspace_user(api, "archiver@example.test")
    agent = _create_agent(api)
    agent_id = agent["agent_id"]
    installation_id = _publish_install(api, agent)
    run = api.post(
        f"/api/installations/{installation_id}/runs",
        json={"task": "Get the weather forecast for Paris"},
    )
    assert run.status_code == 200, run.text
    task_id = run.json()["run"]["task_id"]

    archived = api.delete(f"/api/agents/{agent_id}")
    assert archived.status_code == 200, archived.text
    assert archived.json()["archived"] is True

    assert api.get(f"/api/agents/{agent_id}").status_code == 404
    listed = api.get("/api/agents").json()["agents"]
    assert agent_id not in {item["agent_id"] for item in listed}
    with_archived = api.get("/api/agents?archived=1").json()["agents"]
    match = next(item for item in with_archived if item["agent_id"] == agent_id)
    assert match["archived_at"]

    installations = api.get("/api/installations").json()["installations"]
    mine = next(item for item in installations if item["installation_id"] == installation_id)
    assert mine["enabled"] == 0

    # Execution history survives archival.
    assert api.get(f"/api/tasks/{task_id}").status_code == 200

    restored = api.post(f"/api/agents/{agent_id}/restore")
    assert restored.status_code == 200, restored.text
    assert api.get(f"/api/agents/{agent_id}").status_code == 200


def test_agent_management_isolation(api) -> None:
    register_workspace_user(api, "owner-a@example.test")
    agent = _create_agent(api, name="Private managed agent")
    agent_id = agent["agent_id"]
    api.post("/api/auth/logout")
    register_workspace_user(api, "intruder@example.test")

    assert api.patch(f"/api/agents/{agent_id}", json={"summary": "hijacked"}).status_code == 404
    assert api.delete(f"/api/agents/{agent_id}").status_code == 404
    assert api.get(f"/api/agents/{agent_id}/readiness").status_code == 404
    assert api.get(f"/api/agents/{agent_id}/runs").status_code == 404


def test_agent_runs_and_messages_endpoints(api) -> None:
    register_workspace_user(api, "runner@example.test")
    agent = _create_agent(api)
    installation_id = _publish_install(api, agent)
    run = api.post(
        f"/api/installations/{installation_id}/runs",
        json={"task": "What is the weather in Lahore?"},
    )
    assert run.status_code == 200, run.text
    task_id = run.json()["run"]["task_id"]

    runs = api.get(f"/api/agents/{agent['agent_id']}/runs").json()
    assert runs["count"] >= 1
    task_runs = [item for item in runs["runs"] if item["kind"] == "task"]
    assert any(item["task_id"] == task_id for item in task_runs)

    messages = api.get(f"/api/agents/{agent['agent_id']}/messages").json()
    assert messages["count"] >= 1
    assert all(item["task_id"] == task_id for item in messages["messages"][:1])
    assert messages["messages"][0]["sender"]


def test_installation_config_default_documents(api) -> None:
    register_workspace_user(api, "docs-config@example.test")
    upload = api.post(
        "/api/documents",
        files={"file": ("paris.txt", b"Paris is the capital of France.\n", "text/plain")},
    )
    assert upload.status_code == 200, upload.text
    document_id = upload.json()["document"]["document_id"]

    created = api.post(
        "/api/agents",
        json={
            "name": "Config doc tester",
            "summary": "Answers weather questions from connected services.",
            "instructions": "Use the forecast capability directly for the requested city and report the temperature.",
            "category": "research",
            "visibility": "private",
            "capabilities": ["nominatim-geocode", "open-meteo-forecast"],
        },
    )
    assert created.status_code == 200, created.text
    agent = created.json()["agent"]
    installation_id = _publish_install(api, agent)

    configured = api.patch(
        f"/api/installations/{installation_id}",
        json={"config": {"document_ids": [document_id]}},
    )
    assert configured.status_code == 200, configured.text
    assert configured.json()["installation"]["config"]["document_ids"] == [document_id]

    bogus = api.patch(
        f"/api/installations/{installation_id}",
        json={"config": {"document_ids": ["doc_missing"]}},
    )
    assert bogus.status_code == 404

    # Runs without explicit document_ids fall back to the configured defaults.
    # With a document attached the planner tries to ground the answer in it
    # (AnswerFromDocument sub-goal); offline that capability has no eligible
    # tool, so the run fails — but the failure proves the configured document
    # was attached. An explicit empty document list runs the plain path.
    grounded = api.post(
        f"/api/installations/{installation_id}/runs",
        json={"task": "What is the weather in Paris?"},
    )
    assert grounded.status_code == 200, grounded.text
    grounded_run = grounded.json()["run"]
    assert "AnswerFromDocument" in str(grounded_run.get("answer") or grounded_run.get("error") or "")

    plain = api.post(
        f"/api/installations/{installation_id}/runs",
        json={"task": "What is the weather in Paris?", "document_ids": []},
    )
    assert plain.status_code == 200, plain.text
    assert plain.json()["run"]["status"] == "completed"
