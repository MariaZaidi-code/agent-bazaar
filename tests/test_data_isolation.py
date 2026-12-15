from __future__ import annotations

import secrets

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.providers.document_provider import DocumentStore


def test_guest_tasks_are_isolated_by_browser(tmp_path) -> None:
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    with TestClient(create_app(settings)) as owner:
        owner.get("/api/auth/me")
        task_response = owner.post("/api/tasks", json={"task": "What is the temperature in Lahore tomorrow?"})
        assert task_response.status_code == 200
        task_id = task_response.json()["task_id"]
        owner_cookie = owner.cookies.get("ab_guest")
        assert owner_cookie

        stranger_cookie = secrets.token_urlsafe(32)
        # Send the stranger's cookie as the only Cookie header: httpx merges a
        # per-request ``cookies=`` argument with the client jar, so the owner's
        # own guest cookie would still win and this would not test isolation.
        stranger = {"Cookie": f"ab_guest={stranger_cookie}"}
        assert owner.get(f"/api/tasks/{task_id}", headers=stranger).status_code == 404
        recent = owner.get("/api/tasks/recent", headers=stranger).json()
        assert task_id not in {item["task_id"] for item in recent["tasks"]}

        assert owner.get(f"/api/tasks/{task_id}", cookies={"ab_guest": owner_cookie}).status_code == 200


def test_signed_in_mutations_require_csrf_header(tmp_path) -> None:
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    with TestClient(create_app(settings)) as client:
        registered = client.post(
            "/api/auth/register",
            json={"email": "csrf@example.test", "password": "correct-horse", "display_name": "CSRF"},
        )
        assert registered.status_code == 200
        assert client.put("/api/platform/settings", json={"theme": "light"}).status_code == 403

        token = client.cookies.get("csrf_token")
        response = client.put(
            "/api/platform/settings",
            json={"theme": "light"},
            headers={"X-CSRF-Token": token or ""},
        )
        assert response.status_code == 200


def test_private_document_with_seed_name_stays_private_after_restart(tmp_path) -> None:
    settings = Settings(runtime_dir=tmp_path / "runtime")
    store = DocumentStore(settings)
    private = store.add_document(
        "agent_bazaar_project_brief.txt",
        b"A private project brief belonging to one user, not the public seed.",
        owner_user_id="user_private",
        owner_workspace_id="workspace_private",
    )

    reopened = DocumentStore(settings)
    row = reopened.get(private.document_id)
    assert row is not None
    assert row["visibility"] == "private"
    assert row["owner_user_id"] == "user_private"
    visible_ids = {
        item["document_id"] for item in reopened.list_accessible("user_other", "workspace_other", True)
    }
    assert private.document_id not in visible_ids
