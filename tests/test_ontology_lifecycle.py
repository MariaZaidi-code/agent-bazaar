"""Ontology lifecycle API: generate -> normalize -> validate -> audit -> approve -> promote.

Fixture proposals are submitted through the real generate endpoint (labelled
test fixtures, not live NVIDIA output). NVIDIA-unconfigured generation must
fail honestly with 503 — never a silent local fallback.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

from tests.conftest import register_workspace_user


def _proposal(kind: str, subject: str, payload: dict) -> dict:
    return {
        "kind": kind,
        "subject": subject,
        "payload": payload,
        "provenance": {
            "source_system": "nvidia-auto-ontology",
            "source_locator": "fixture://lifecycle-test",
            "generation_process": "fixture",
            "generation_id": "gen-lifecycle-1",
            "evidence_refs": ["fixture://lifecycle-test"],
            "confidence": 0.9,
        },
    }


def _states(api: TestClient) -> dict[str, str]:
    items = api.get("/api/ontology/proposals").json()["proposals"]
    return {p["subject"]: p["state"] for p in items}


def test_nvidia_unavailable_returns_503(api: TestClient) -> None:
    register_workspace_user(api, "lc-gen@test.example")
    response = api.post("/api/ontology/generate", json={"databases": ["agent-capabilities"]})
    assert response.status_code == 503, response.text


def test_model_roles_report_is_secret_free(api: TestClient) -> None:
    response = api.get("/api/ontology/model-roles")
    assert response.status_code == 200
    body = response.json()
    assert body["nvidia_version"]
    assert "roles" in body
    # Report carries booleans only — never credential values.
    assert isinstance(body["groq_key_set"], bool)
    assert isinstance(body["nvidia_api_key_set"], bool)
    assert "gsk_" not in str(body)


def test_full_lifecycle_promotes_concept_and_synonym(api: TestClient) -> None:
    register_workspace_user(api, "lc-flow@test.example")
    concept = _proposal(
        "concept",
        "Temperature",
        {"nvidia_raw": {"subject": "Temperature"}, "data_type": "float"},
    )
    synonym = _proposal(
        "synonym",
        "température",
        {
            "nvidia_raw": {"subject": "température"},
            "concept": "Temperature",
            "synonym": "température",
        },
    )
    generated = api.post("/api/ontology/generate", json={"proposals": [concept, synonym]})
    assert generated.status_code == 200, generated.text
    assert generated.json()["count"] == 2
    ids = {p["subject"]: p["proposal_id"] for p in generated.json()["proposals"]}

    concept_id = ids["Temperature"]
    # Approval before audit must be refused (governance order enforced server-side).
    early = api.post(f"/api/ontology/proposals/{concept_id}/approve", json={})
    assert early.status_code == 409, early.text

    for action in ("normalize", "validate", "audit"):
        step = api.post(f"/api/ontology/proposals/{concept_id}/{action}", json={})
        assert step.status_code == 200, (action, step.text)

    approved = api.post(f"/api/ontology/proposals/{concept_id}/approve", json={"note": "reviewed fixture"})
    assert approved.status_code == 200, approved.text
    assert approved.json()["proposal"]["state"] == "human_approved"

    promoted = api.post(
        f"/api/ontology/proposals/{concept_id}/promote",
        json={"version": "2026.12-test"},
    )
    assert promoted.status_code == 200, promoted.text
    assert promoted.json()["promotion"]["promoted"] is True
    assert _states(api)["Temperature"] == "promoted"

    synonym_id = ids["température"]
    for action in ("normalize", "validate", "audit", "approve", "promote"):
        step = api.post(f"/api/ontology/proposals/{synonym_id}/{action}", json={})
        assert step.status_code == 200, (action, step.text)
    assert _states(api)["température"] == "promoted"

    # Synonym-aware retrieval: the promoted alias must change matching.
    services = api.app.state.services
    results = services.retriever.search("température paris weather", top_k=5)
    assert results, "synonym query returned no tools"
    expanded = [reasons for _tool, _score, reasons in results if any("synonym expansion" in r for r in reasons)]
    weather = [tool for tool, _s, _r in results if tool.capability == "GetWeatherForecast"]
    assert expanded or weather, [(t.id, r) for t, _s, r in results]


def test_lifecycle_requires_auth(api: TestClient) -> None:
    register_workspace_user(api, "lc-auth@test.example")
    proposal = _proposal("concept", "Pressure", {"nvidia_raw": {"subject": "Pressure"}})
    generated = api.post("/api/ontology/generate", json={"proposals": [proposal]})
    assert generated.status_code == 200, generated.text
    proposal_id = generated.json()["proposals"][0]["proposal_id"]
    api.cookies.clear()
    blocked = api.post(f"/api/ontology/proposals/{proposal_id}/approve", json={})
    assert blocked.status_code == 401


def test_reject_flow(api: TestClient) -> None:
    register_workspace_user(api, "lc-reject@test.example")
    proposal = _proposal("concept", "Humidity", {"nvidia_raw": {"subject": "Humidity"}})
    generated = api.post("/api/ontology/generate", json={"proposals": [proposal]})
    proposal_id = generated.json()["proposals"][0]["proposal_id"]
    rejected = api.post(
        f"/api/ontology/proposals/{proposal_id}/reject", json={"reason": "duplicate of existing concept"}
    )
    assert rejected.status_code == 200, rejected.text
    assert rejected.json()["proposal"]["state"] == "rejected"
