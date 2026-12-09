"""U9: Usage analytics — page containers, admin overview access, read-only feeds.

The page markup hosts both the existing platform.js renderer containers
(analytics-metrics/-chart/-tools/-capabilities) and the new SVG/admin/service
sections. /api/analytics payload shape is already covered by test_platform.py
and the page marker by test_api.py, so this file checks what is new.
"""
from __future__ import annotations

from tests.conftest import register_workspace_user


def test_analytics_page_hosts_renderer_and_extension_containers(api) -> None:
    page = api.get("/analytics")
    assert page.status_code == 200
    html = page.text
    markers = (
        "Usage analytics",
        'data-view="analytics"',
        'href="/analytics"',  # nav link
        # containers rendered by the existing platform.js renderer
        'id="analytics-metrics"',
        'id="analytics-chart"',
        'id="analytics-tools"',
        'id="analytics-capabilities"',
        # containers rendered by the new views/analytics.js module
        'id="analytics-trend"',
        'id="analytics-outcomes"',
        'id="analytics-service"',
        'id="analytics-admin"',
        'id="analytics-admin-panel"',
        "Task volume trend",
        "Administrator overview",
        "Service metrics",
    )
    for marker in markers:
        assert marker in html, marker


def test_analytics_view_module_is_loaded_on_demand(api) -> None:
    html = api.get("/analytics").text
    # Spec §6: new view JS lives outside the eager bundle and is fetched only
    # when its view is active, so the template must not inline or preload it.
    assert "/static/views/analytics.js" not in html
    assert 'id="analytics-metrics"' in html
    assert 'data-asset' in html  # loadViewModule appends ?v=<asset> for cache-busting


def test_admin_analytics_is_admin_gated_and_reports_real_counts(api) -> None:
    # Signed-out callers never reach the handler (middleware 401), which is why
    # the page only calls this endpoint after /api/auth/me says authenticated.
    assert api.get("/api/admin/analytics").status_code == 401

    register_workspace_user(api, "analytics-admin@test.example")
    response = api.get("/api/admin/analytics")
    assert response.status_code == 200
    payload = response.json()
    for key in (
        "provider_count",
        "tool_count",
        "concept_count",
        "webhook_count",
        "job_count",
        "recent_tasks",
        "trust",
        "mode",
    ):
        assert key in payload, key
    for key in ("provider_count", "tool_count", "concept_count", "webhook_count", "job_count"):
        assert isinstance(payload[key], int), key
        assert payload[key] >= 0, key
    assert isinstance(payload["recent_tasks"], list)
    assert isinstance(payload["trust"], list)
    assert payload["mode"] in {"offline", "live"}


def test_non_admin_member_is_rejected_by_admin_analytics(api) -> None:
    payload = register_workspace_user(api, "analytics-viewer@test.example")
    user_id = payload["user"]["id"]
    # There is no member-management API yet, so simulate an admin demoting the
    # account: removing the membership row makes member_role() return "viewer".
    platform = api.app.state.services.platform
    with platform._lock:
        platform._connection.execute("DELETE FROM memberships WHERE user_id = ?", (user_id,))
        platform._connection.commit()
    # The session cookie survives; the middleware guard must still refuse.
    response = api.get("/api/admin/analytics")
    assert response.status_code == 403
    assert response.json()["detail"] == "Workspace administrator access is required."


def test_analytics_feeds_are_get_only(api) -> None:
    for path in ("/api/analytics", "/api/metrics"):
        assert api.post(path).status_code == 405, path
        assert api.delete(path).status_code == 405, path
    # /api/admin/* is guarded before routing: signed-out mutating requests are
    # refused with 401, and an authenticated admin still gets 405 (GET only).
    assert api.post("/api/admin/analytics").status_code == 401
    register_workspace_user(api, "analytics-readonly@test.example")
    assert api.post("/api/admin/analytics").status_code == 405
    assert api.delete("/api/admin/analytics").status_code == 405
