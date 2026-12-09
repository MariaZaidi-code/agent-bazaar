"""U11: Settings & Admin — page containers, access enforcement, secret hygiene.

The two pages host the existing platform.js renderers (settings-workspaces,
settings-key-list, settings-saved / admin-flags…admin-audit) plus the new
overview, export and preference bindings in views/{settings,admin}.js.
Endpoint payloads already covered by test_platform.py and test_api.py are
not repeated here; this file checks what U11 adds.
"""
from __future__ import annotations

from tests.conftest import register_workspace_user


def test_settings_page_hosts_renderer_and_binding_containers(api) -> None:
    page = api.get("/settings")
    assert page.status_code == 200
    html = page.text
    for marker in (
        'data-view="settings"',
        'href="/settings"',  # nav link
        # containers rendered by the existing platform.js renderer
        'id="settings-account-badge"',
        'id="settings-account"',
        'id="settings-workspaces"',
        'id="settings-key-list"',
        'id="settings-saved"',
        # preference controls bound by views/settings.js
        'id="settings-theme"',
        'id="settings-contrast"',
        'id="settings-notifications"',
        'id="settings-email-notifications"',
        'id="settings-save-status"',
        # workspace + credential forms bound by platform.js/views/settings.js
        'id="workspace-create-form"',
        'id="workspace-create-name"',
        'id="settings-key-form"',
        'id="settings-key-provider"',
        'id="settings-key-value"',
        # honest guest notes and the members placeholder
        'id="settings-workspaces-note"',
        'id="settings-keys-note"',
        'id="settings-role"',
    ):
        assert marker in html, marker
    # The old stub card is gone.
    assert "Manage your preferences in the settings panel." not in html
    # Workspace and credential forms start disabled for guests; views/settings.js
    # enables them only after /api/auth/me confirms a session.
    workspace_input = '<input id="workspace-create-name" name="name" maxlength="80"'
    assert workspace_input + ' placeholder="e.g. Research" autocomplete="off" disabled>' in html
    key_input = '<input id="settings-key-value" name="key" type="password"'
    assert key_input + ' autocomplete="off" placeholder="Paste the key" disabled>' in html


def test_admin_page_hosts_platform_containers_and_new_panels(api) -> None:
    page = api.get("/admin")
    assert page.status_code == 200
    html = page.text
    for marker in (
        'class="page-view admin-page"',
        'data-view="admin"',
        # containers and forms owned by platform.js
        'id="admin-refresh"',
        'id="admin-flags"',
        'id="admin-overrides"',
        'id="admin-override-form"',
        'id="admin-override-tool"',
        'id="admin-override-field"',
        'id="admin-override-value"',
        'id="admin-webhook-form"',
        'id="admin-webhook-url"',
        'id="admin-webhook-event"',
        'id="admin-webhooks"',
        'id="admin-schedule-form"',
        'id="admin-schedule-task"',
        'id="admin-schedule-cadence"',
        'id="admin-schedules"',
        'id="admin-run-due"',
        'id="admin-clear-cache"',
        'id="admin-cache"',
        'id="admin-audit"',
        # containers owned by views/admin.js
        'id="admin-stats"',
        'id="admin-export"',
        'id="admin-export-result"',
        'id="admin-analytics"',
    ):
        assert marker in html, marker
    # Interactive admin controls start disabled; views/admin.js enables them
    # only after /api/auth/me confirms workspace-admin membership.
    assert 'id="admin-refresh" type="button" disabled' in html
    assert 'id="admin-export" type="button" disabled' in html
    assert 'id="admin-clear-cache" type="button" disabled' in html
    assert 'id="admin-run-due" type="button" disabled' in html
    # The old stub card is gone.
    assert "Admin tools are available to workspace administrators." not in html


def test_settings_preferences_roundtrip(api) -> None:
    register_workspace_user(api, "settings-prefs@test.example")
    before = api.get("/api/platform/settings").json()
    assert before["theme"] in {"dark", "light", "contrast", "system"}
    response = api.put("/api/platform/settings", json={"notifications": False, "theme": "light"})
    assert response.status_code == 200
    after = api.get("/api/platform/settings").json()
    assert after["notifications"] is False
    assert after["theme"] == "light"
    # Invalid themes are coerced server-side rather than stored; the UI
    # re-syncs from this answer instead of assuming the write stuck.
    api.put("/api/platform/settings", json={"theme": "neon"})
    assert api.get("/api/platform/settings").json()["theme"] == "dark"


def test_api_keys_are_listed_masked_and_never_returned(api) -> None:
    register_workspace_user(api, "settings-keys@test.example")
    created = api.post(
        "/api/api-keys",
        json={"provider": "nvidia", "key": "super-secret-value-9876"},
    )
    assert created.status_code == 200
    assert "super-secret-value-9876" not in created.text
    keys = api.get("/api/api-keys").json()["keys"]
    assert len(keys) == 1
    entry = keys[0]
    assert entry["provider"] == "nvidia"
    assert "super-secret-value-9876" not in str(entry)
    assert entry["masked"].startswith("*")
    assert entry["masked"].endswith("9876")
    removed = api.delete("/api/api-keys/nvidia")
    assert removed.status_code == 200
    assert api.get("/api/api-keys").json()["keys"] == []


def test_admin_feeds_require_workspace_admin(api) -> None:
    feeds = ("/api/admin/stats", "/api/admin/export", "/api/admin/analytics")
    # Guest: refused by the middleware before routing.
    for path in feeds:
        assert api.get(path).status_code == 401, path
    # Signed-in workspace admin: allowed, with the fields views/admin.js renders.
    register_workspace_user(api, "settings-admin@test.example")
    stats = api.get("/api/admin/stats")
    assert stats.status_code == 200
    for key in (
        "version",
        "uptime_seconds",
        "mode",
        "requests",
        "jobs",
        "webhooks",
        "knowledge_available",
        "rate_limit",
    ):
        assert key in stats.json(), key
    export = api.get("/api/admin/export")
    assert export.status_code == 200
    for key in (
        "exported_at",
        "tasks",
        "providers",
        "tools",
        "trust",
        "scheduled_runs",
        "webhooks",
        "mode",
    ):
        assert key in export.json(), key
    analytics = api.get("/api/admin/analytics")
    assert analytics.status_code == 200


def test_non_admin_member_is_rejected_by_admin_controls(api) -> None:
    payload = register_workspace_user(api, "settings-viewer@test.example")
    user_id = payload["user"]["id"]
    # There is no member-management API yet, so simulate an admin demoting the
    # account: removing the membership row makes member_role() return "viewer".
    platform = api.app.state.services.platform
    with platform._lock:
        platform._connection.execute("DELETE FROM memberships WHERE user_id = ?", (user_id,))
        platform._connection.commit()
    for path in ("/api/admin/stats", "/api/admin/export", "/api/admin/analytics"):
        response = api.get(path)
        assert response.status_code == 403, path
        assert response.json()["detail"] == "Workspace administrator access is required."
    # Their own settings feed keeps working — only admin data is refused.
    assert api.get("/api/platform/settings").status_code == 200


def test_admin_and_account_writes_are_guarded(api) -> None:
    # Signed-out mutations are refused before routing.
    assert api.put("/api/admin/flags", json={"enabled": True}).status_code == 401
    assert api.put("/api/admin/flags/marketplace", json={"enabled": True}).status_code == 401
    assert api.post("/api/webhooks", json={"url": "https://example.com/hook"}).status_code == 401
    assert api.post("/api/api-keys", json={"provider": "nvidia", "key": "nope-1234"}).status_code == 401
    # /api/cache is not under /api/admin/*: its handler's require_admin answers.
    cache = api.delete("/api/cache")
    assert cache.status_code == 403
    assert cache.json()["detail"] == "Only workspace admins can do that."
    # Signed-in non-admins (viewer simulation) are refused admin writes too.
    payload = register_workspace_user(api, "settings-writes@test.example")
    user_id = payload["user"]["id"]
    platform = api.app.state.services.platform
    with platform._lock:
        platform._connection.execute("DELETE FROM memberships WHERE user_id = ?", (user_id,))
        platform._connection.commit()
    assert api.put("/api/admin/flags/marketplace", json={"enabled": True}).status_code == 403
    assert api.delete("/api/cache").status_code == 403
    # Non-admin account writes stay available for their own data.
    assert api.post("/api/api-keys", json={"provider": "nvidia", "key": "own-key-5678"}).status_code == 200
