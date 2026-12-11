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


def test_shell_routes_all_serve_index(api: TestClient) -> None:
    for path in ["/", "/tasks", "/marketplace", "/ontology", "/runs"]:
        response = api.get(path)
        assert response.status_code == 200, path
        assert "/static/agentbazaar/app.js" in response.text, path
