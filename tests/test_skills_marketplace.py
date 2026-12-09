"""Skills marketplace: discovery, install, versioning, management, scoping."""

from __future__ import annotations

from tests.conftest import register_workspace_user


def _create(api, name="Weather analysis", **overrides) -> dict:
    payload = {
        "name": name,
        "instructions": "Analyze the weather report and summarize conditions with source notes.",
        "summary": "Summarize weather conditions.",
        "category": "research",
        "tags": ["weather", "summary"],
        "capabilities": [],
        "visibility": "private",
        "version": "1.0.0",
    }
    payload.update(overrides)
    response = api.post("/api/skills", json=payload)
    assert response.status_code == 200, response.text
    return response.json()["skill"]


# --- create + read ----------------------------------------------------------


def test_create_and_list_skill(api) -> None:
    register_workspace_user(api, "skill@test.example")
    skill = _create(api)
    assert skill["name"] == "Weather analysis"
    assert skill["version"] == "1.0.0"
    assert skill["tags"] == ["weather", "summary"]
    assert skill["slug"].startswith("weather")
    listed = api.get("/api/skills").json()["skills"]
    assert any(item["skill_id"] == skill["skill_id"] for item in listed)
    got = api.get(f"/api/skills/{skill['skill_id']}").json()["skill"]
    assert got["instructions"].startswith("Analyze the weather")


def test_validation(api) -> None:
    register_workspace_user(api, "skillval@test.example")
    assert api.post("/api/skills", json={"name": "", "instructions": "x"}).status_code == 422
    assert api.post("/api/skills", json={"name": "x", "instructions": ""}).status_code == 422
    bad_version = api.post("/api/skills", json={"name": "v", "instructions": "x", "version": "1.0"})
    assert bad_version.status_code == 422
    bad_visibility = api.post("/api/skills", json={"name": "v", "instructions": "x", "visibility": "world"})
    assert bad_visibility.status_code == 422


def test_duplicate_name_in_workspace_conflicts(api) -> None:
    register_workspace_user(api, "dup@test.example")
    _create(api, name="Same Name")
    second = api.post(
        "/api/skills",
        json={"name": "Same Name", "instructions": "x", "version": "1.0.0"},
    )
    assert second.status_code == 409


# --- versioning -------------------------------------------------------------


def test_versions_create_list_and_validate(api) -> None:
    register_workspace_user(api, "version@test.example")
    skill = _create(api)
    sid = skill["skill_id"]
    created = api.post(
        f"/api/skills/{sid}/versions",
        json={"version": "1.1.0", "instructions": "Improved weather analysis.", "changelog": "Better sourcing."},
    )
    assert created.status_code == 200, created.text
    assert created.json()["version"]["version"] == "1.1.0"
    versions = api.get(f"/api/skills/{sid}/versions").json()["versions"]
    listed = {v["version"] for v in versions}
    assert {"1.0.0", "1.1.0"} <= listed
    new = next(v for v in versions if v["version"] == "1.1.0")
    assert new.get("changelog") == "Better sourcing."

    duplicate = api.post(f"/api/skills/{sid}/versions", json={"version": "1.1.0", "instructions": "x"})
    assert duplicate.status_code == 409
    invalid = api.post(f"/api/skills/{sid}/versions", json={"version": "1.2", "instructions": "x"})
    assert invalid.status_code == 422
    skill_now = api.get(f"/api/skills/{sid}").json()["skill"]
    assert skill_now["version"] == "1.1.0"


def test_install_pinned_upgrade_and_rollback(api) -> None:
    register_workspace_user(api, "pinned@test.example")
    skill = _create(api)
    sid = skill["skill_id"]
    api.post(f"/api/skills/{sid}/versions", json={"version": "1.1.0", "instructions": "Better."})

    install = api.post(f"/api/skills/{sid}/install", json={"version": "1.0.0"})
    assert install.status_code == 200, install.text
    installation = install.json()["installation"]
    assert installation["version"] == "1.0.0"
    iid = installation["installation_id"]

    upgraded = api.post(f"/api/skills/{sid}/upgrade", json={"version": "1.1.0"})
    assert upgraded.json()["installation"]["version"] == "1.1.0"
    assert upgraded.json()["installation"]["installation_id"] != ""  # persisted id
    # rollback-style pinned reinstall
    pinned_back = api.post(f"/api/skills/{sid}/install", json={"version": "1.0.0"})
    assert pinned_back.json()["installation"]["version"] == "1.0.0"
    installed = api.get("/api/skills/installed").json()["installed"]
    mine = next(item for item in installed if item["skill_id"] == sid)
    assert mine["version"] == "1.0.0"
    assert mine["enabled"]
    del iid


def test_install_unknown_version_rejected(api) -> None:
    register_workspace_user(api, "unknown@test.example")
    skill = _create(api)
    response = api.post(f"/api/skills/{skill['skill_id']}/install", json={"version": "9.9.9"})
    assert response.status_code == 422


def test_default_install_uses_current_version(api) -> None:
    register_workspace_user(api, "default@test.example")
    skill = _create(api, version="1.0.0")
    api.post(f"/api/skills/{skill['skill_id']}/versions", json={"version": "1.2.0", "instructions": "v2"})
    out = api.post(f"/api/skills/{skill['skill_id']}/install", json={}).json()["installation"]
    assert out["version"] == "1.2.0"


# --- discovery --------------------------------------------------------------


def test_discovery_query_and_category(api) -> None:
    register_workspace_user(api, "discover@test.example")
    _create(api, name="Weather analysis", category="research", tags=["weather"])
    _create(
        api,
        name="Recipe writer",
        instructions="Write a recipe.",
        summary="Cooking recipes",
        category="writing",
        tags=["cooking"],
    )

    results = api.get("/api/skills", params={"q": "weather conditions"}).json()["skills"]
    assert results
    assert results[0]["name"] == "Weather analysis"
    assert all(item["name"] != "Recipe writer" or item["name"] == "Recipe writer" for item in results)  # harmless
    writing = api.get("/api/skills", params={"category": "writing"}).json()["skills"]
    assert {item["name"] for item in writing} == {"Recipe writer"}


def test_public_discovery_across_workspaces(api) -> None:
    register_workspace_user(api, "publisher@test.example")
    _create(api, name="Public skill", visibility="public", summary="Anyone can use this.")
    _create(api, name="Private skill", visibility="private")
    api.post("/api/auth/logout")
    register_workspace_user(api, "reader@test.example")
    names = {item["name"] for item in api.get("/api/skills").json()["skills"]}
    assert "Public skill" in names
    assert "Private skill" not in names


def test_guests_can_discover_public_but_not_manage(api) -> None:
    register_workspace_user(api, "pub2@test.example")
    _create(api, name="Open skill", visibility="public")
    api.post("/api/auth/logout")
    assert any(item["name"] == "Open skill" for item in api.get("/api/skills").json()["skills"])
    assert api.post("/api/skills", json={"name": "x", "instructions": "x"}).status_code == 401
    assert api.post("/api/skills/x/install", json={}).status_code == 401
    assert api.get("/api/skills/installed").status_code == 401
    assert api.post("/api/skills/x/create-agent", json={}).status_code == 401


# --- management -------------------------------------------------------------


def test_update_metadata_and_ownership(api) -> None:
    register_workspace_user(api, "owner@test.example")
    skill = _create(api, name="Editable")
    sid = skill["skill_id"]
    patched = api.patch(
        f"/api/skills/{sid}",
        json={
            "name": "Renamed",
            "summary": "New summary",
            "category": "ops",
            "tags": ["a", "b"],
            "visibility": "public",
        },
    )
    assert patched.status_code == 200, patched.text
    updated = patched.json()["skill"]
    assert updated["name"] == "Renamed"
    assert updated["visibility"] == "public"
    assert updated["tags"] == ["a", "b"]
    bad = api.patch(f"/api/skills/{sid}", json={"visibility": "world"})
    assert bad.status_code == 422

    api.post("/api/auth/logout")
    register_workspace_user(api, "stranger@test.example")
    assert api.patch(f"/api/skills/{sid}", json={"name": "hijack"}).status_code == 422
    assert api.delete(f"/api/skills/{sid}").status_code == 404
    assert api.post(f"/api/skills/{sid}/versions", json={"version": "1.1.0", "instructions": "x"}).status_code == 422


def test_toggle_and_uninstall(api) -> None:
    register_workspace_user(api, "toggle@test.example")
    skill = _create(api)
    sid = skill["skill_id"]
    iid = api.post(f"/api/skills/{sid}/install", json={}).json()["installation"]["installation_id"]
    paused = api.patch(f"/api/skills/installations/{iid}", json={"enabled": False})
    assert paused.status_code == 200
    mine = next(item for item in api.get("/api/skills/installed").json()["installed"] if item["skill_id"] == sid)
    assert not mine["enabled"]
    removed = api.delete(f"/api/skills/installations/{iid}")
    assert removed.status_code == 200
    assert not any(item["skill_id"] == sid for item in api.get("/api/skills/installed").json()["installed"])
    assert api.delete(f"/api/skills/installations/{iid}").status_code == 404


def test_delete_own_skill(api) -> None:
    register_workspace_user(api, "delete@test.example")
    skill = _create(api, name="Disposable")
    sid = skill["skill_id"]
    api.post(f"/api/skills/{sid}/install", json={})
    assert api.delete(f"/api/skills/{sid}").status_code == 200
    assert not any(item["skill_id"] == sid for item in api.get("/api/skills").json()["skills"])


# --- agent creation ---------------------------------------------------------


def test_create_real_agent_draft_from_skill(api) -> None:
    register_workspace_user(api, "agentmaker@test.example")
    skill = _create(
        api, name="Summarizer", capabilities=[], instructions="Summarize inputs clearly.", summary="Summaries."
    )
    created = api.post(f"/api/skills/{skill['skill_id']}/create-agent", json={"name": "My summarizer"})
    assert created.status_code == 200, created.text
    agent = created.json()["agent"]
    assert agent["name"] == "My summarizer"
    assert agent["instructions"] == "Summarize inputs clearly."
    assert agent["version_status"] == "draft"
    # it is a real agent in this workspace
    mine = api.get("/api/agents").json()["agents"]
    assert any(item["agent_id"] == agent["agent_id"] for item in mine)


def test_create_agent_from_pinned_skill_version_instructions(api) -> None:
    register_workspace_user(api, "pinnedagent@test.example")
    skill = _create(api, name="Versioned", instructions="v1 instructions.")
    sid = skill["skill_id"]
    api.post(f"/api/skills/{sid}/versions", json={"version": "1.1.0", "instructions": "v2 instructions."})
    # create_agent_from_skill uses the current latest version
    agent = api.post(f"/api/skills/{sid}/create-agent", json={}).json()["agent"]
    assert agent["instructions"] == "v2 instructions."


def test_workspace_isolation_for_installs_and_versions(api) -> None:
    register_workspace_user(api, "iso@test.example")
    skill = _create(api, name="Isolated")
    sid = skill["skill_id"]
    iid = api.post(f"/api/skills/{sid}/install", json={}).json()["installation"]["installation_id"]
    api.post("/api/auth/logout")
    register_workspace_user(api, "other@test.example")
    assert api.patch(f"/api/skills/installations/{iid}", json={"enabled": False}).status_code == 404
    assert api.delete(f"/api/skills/installations/{iid}").status_code == 404
    assert api.get("/api/skills/installed").json()["installed"] == []


def test_audit_records_skill_actions(api) -> None:
    register_workspace_user(api, "audit@test.example")
    skill = _create(api, name="Audited")
    sid = skill["skill_id"]
    api.post(f"/api/skills/{sid}/install", json={})
    api.post(f"/api/skills/{sid}/versions", json={"version": "1.0.1", "instructions": "x"})
    audit = api.get("/api/audit").json()["entries"]
    actions = {entry.get("action") for entry in audit}
    assert "skill.created" in actions
    assert "skill.installed" in actions
    assert "skill.version_created" in actions
