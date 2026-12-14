"""U7: /ontology explorer route, GET-only ontology APIs, NVIDIA copy, read-only."""
from __future__ import annotations


def test_ontology_page_is_registered_with_nav_and_nvidia_copy(api) -> None:
    page = api.get("/ontology")
    assert page.status_code == 200, page.text
    html = page.text
    # pres.docx: Ontology is backend infrastructure, not a user-facing nav
    # section. The /ontology route still serves; the sidebar must not link it.
    assert 'data-page="ontology"' not in html, "sidebar must not link the explorer"
    assert 'data-page="workflows"' in html
    js = api.get("/static/agentbazaar/app.js").text
    assert "NVIDIA generation" in js, "mandatory NVIDIA lifecycle copy"
    assert "Human review" in js
    assert "KG promotion" in js
    assert "/api/ontology/proposals" in js
    assert "/api/ontology/generate" in js


def test_ontology_apis_are_get_only_and_read_only(api) -> None:
    payload = api.get("/api/ontology").json()
    assert "summary" in payload and "concepts" in payload
    summary = payload["summary"]
    assert isinstance(summary["concepts"], int)
    assert isinstance(summary["units"], int)
    assert isinstance(summary["capabilities"], int)
    assert isinstance(summary["violations"], list)
    for concept in payload["concepts"]:
        assert concept["concept"]
        assert isinstance(concept["parents"], list)

    # GET-only: no write verbs exist on the ontology routes
    for path in ("/api/ontology", "/api/ontology/version", "/api/ontology/proposals", "/api/ontology/impact"):
        assert api.post(path).status_code == 405, path
        assert api.delete(path).status_code == 405, path

    versions = api.get("/api/ontology/version").json()
    assert versions["read_only"] is True
    assert isinstance(versions["versions"], list)

    proposals = api.get("/api/ontology/proposals").json()
    assert proposals["read_only"] is True

    subject = payload["concepts"][0]["concept"] if payload["concepts"] else "Entity"
    impact = api.get("/api/ontology/impact", params={"subject": subject}).json()
    assert impact["read_only"] is True
    report = impact["impact"]
    assert report["subject"] == subject
    assert isinstance(report["affected_tools"], list)
    assert isinstance(report["affected_capabilities"], list)
    assert report["severity"] in {"low", "medium", "high"}


def test_ontology_impact_requires_subject(api) -> None:
    assert api.get("/api/ontology/impact").status_code == 422
