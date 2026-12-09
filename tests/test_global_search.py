"""U12: Global search palette — markup wiring, honest labelling, guest-safe sources.

The palette matches pages, tools and concepts in app.js; views/search.js adds
agents, workflows and documents from three existing read-only endpoints. The
cross-resource server search stays registered for a later phase, so this file
also pins that no invented search route ships in the module.
"""
from __future__ import annotations


def test_palette_markup_hosts_the_extended_search(api) -> None:
    page = api.get("/")
    assert page.status_code == 200
    html = page.text
    for marker in (
        'id="command-palette"',
        'id="command-input"',
        'id="command-results"',
        # U12: the placeholder now names the real resource groups.
        'placeholder="Search pages, tools, agents, workflows, files, runs',
        # Honest label: matching happens client-side over fetched lists.
        "Lists matched in your browser",
        # The resource module loads with the page (palette exists everywhere).
        'src="/static/views/search.js',
    ):
        assert marker in html, marker
    # Keyboard hints are hidden on touch-sized palettes, the label is not.
    assert html.count('class="kbd-hint"') == 3


def test_search_module_is_served_and_scoped_to_existing_endpoints(api) -> None:
    asset = api.get("/static/views/search.js")
    assert asset.status_code == 200
    body = asset.text
    for endpoint in ("/api/marketplace/agents", "/api/workflows/graph", "/api/documents", "/api/auth/me"):
        assert endpoint in body, endpoint
    # No invented cross-resource search route (Phase 6 owns server search).
    assert "/api/search" not in body
    # The app.js hook is the only integration point.
    assert "ABzPaletteExtras" in body


def test_palette_sources_and_auth_gate(api) -> None:
    # Guest-safe reads: fetched for every visitor without a console error.
    for path in ("/api/marketplace/agents", "/api/documents", "/api/auth/me"):
        assert api.get(path).status_code == 200, path
    # The graph route answers 401 without a session, which is why
    # views/search.js fetches it only after /api/auth/me confirms a session.
    assert api.get("/api/workflows/graph").status_code == 401
