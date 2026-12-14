"""Contract tests for the integrated premium frontend shell (agentbazaar package)."""
from __future__ import annotations

from fastapi.testclient import TestClient


def test_shell_serves_package_assets(api: TestClient) -> None:
    page = api.get("/dashboard")
    assert page.status_code == 200
    assert "/static/agentbazaar/styles.css" in page.text
    assert "/static/agentbazaar/app.js" in page.text
    # CSP forbids external fonts; the shell must not reference them.
    assert "fonts.googleapis.com" not in page.text
    assert "fonts.gstatic.com" not in page.text


def test_package_assets_are_served(api: TestClient) -> None:
    css = api.get("/static/agentbazaar/styles.css")
    assert css.status_code == 200
    assert ".sidebar" in css.text
    assert "DM Sans" not in css.text
    assert "Manrope" not in css.text

    js = api.get("/static/agentbazaar/app.js")
    assert js.status_code == 200
    # Auth gate + real endpoint wiring from the integration.
    assert "renderLogin" in js.text
    assert "/api/marketplace/match" in js.text
    assert "/api/auth/settings" in js.text
    assert "fonts.googleapis" not in js.text
    # My Agents module: lifecycle/readiness/runs/wizard wiring.
    assert "/readiness" in js.text
    assert "/runs?limit=50" in js.text
    assert "agent-wizard-form" in js.text
    assert "install-agent-direct" in js.text
    assert "help:helpPage" in js.text
    assert "docs:docsPage" in js.text
    assert "approvals:approvalsPage" in js.text
    assert "Based only on retrieved evidence" in js.text
    assert "dagData:{}" in js.text


def test_shell_routes_all_serve_index(api: TestClient) -> None:
    for path in [
        "/",
        "/tasks",
        "/marketplace",
        "/ontology",
        "/runs",
        "/help",
        "/docs",
        "/knowledge-graph",
        "/approvals",
        "/settings",
    ]:
        response = api.get(path)
        assert response.status_code == 200, path
        assert "/static/agentbazaar/app.js" in response.text, path


def test_navigation_is_grouped_and_expanded_for_laptop_shell(api: TestClient) -> None:
    page = api.get("/dashboard").text
    app_js = api.get("/static/agentbazaar/app.js").text
    assert '<nav class="nav" aria-label="Workspace navigation">' in page
    for group in ["workspace", "integrations", "knowledge", "operations", "governance", "admin"]:
        assert f'data-nav-group="{group}"' in page
        assert f'data-nav-items="{group}"' in page
    assert 'data-nav-items="workspace"' in page
    assert 'data-nav-items="integrations"' in page
    # Groups start expanded (discoverable); users can collapse per-group and
    # the choice persists via persistNavGroup/localStorage.
    assert 'class="nav-group-items" data-nav-items="integrations"' in page
    assert 'aria-expanded="true"' in page
    for destination in [
        "dashboard", "my-agents", "marketplace", "workflows", "providers",
        "registries", "documents", "rag",
        "executions", "collaboration", "schedules", "monitoring",
        "analytics", "trust", "evaluations", "audit", "settings", "admin",
        "api-keys",
    ]:
        assert f'data-page="{destination}"' in page
    # Gate 5 consolidation: Skills lives on the Agent Marketplace tab strip,
    # Provider/Tool catalogues on the API Marketplace tab strip. Their
    # direct routes (/skills, /provider-catalog, /tool-catalog) still render.
    for merged in ("skills", "provider-catalog", "tool-catalog"):
        assert f'data-page="{merged}"' not in page
    assert 'data-action="mkt-tab"' in app_js
    assert 'data-action="prov-tab"' in app_js
    assert 'data-page="ontology"' not in page
    assert "function expandNavGroupFor(page)" in app_js
    assert "function persistNavGroup(name,collapsed)" in app_js
    assert "setNavGroup(name,now);persistNavGroup(name,now)" in app_js


def test_latest_premium_palette_is_served(api: TestClient) -> None:
    css = api.get("/static/agentbazaar/pages.css").text
    for color in [
        "#F6F7F4", "#FFFFFF", "#202923", "#315C48", "#438B72",
        "#287D86", "#527D9B", "#D78B55", "#D6A34D", "#29332E",
    ]:
        assert color in css
