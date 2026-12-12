"""Knowledge collections: CRUD, isolation, and run-time document resolution."""
from __future__ import annotations

from tests.conftest import register_workspace_user


def _upload(api, name="karachi.txt", text="Karachi is a coastal city in Pakistan.\n") -> str:
    resp = api.post("/api/documents", files={"file": (name, text.encode(), "text/plain")})
    assert resp.status_code == 200, resp.text
    return resp.json()["document"]["document_id"]


def test_collection_crud_and_isolation(api) -> None:
    register_workspace_user(api, "coll-owner@example.test")
    doc_id = _upload(api)
    created = api.post(
        "/api/knowledge-collections",
        json={"name": "Geography notes", "description": "City facts", "document_ids": [doc_id]},
    )
    assert created.status_code == 200, created.text
    collection = created.json()["collection"]
    assert collection["document_ids"] == [doc_id]

    listed = api.get("/api/knowledge-collections").json()["collections"]
    assert any(item["collection_id"] == collection["collection_id"] for item in listed)

    bogus = api.post(
        "/api/knowledge-collections",
        json={"name": "Bad", "document_ids": ["doc_missing"]},
    )
    assert bogus.status_code == 404

    updated = api.patch(
        f"/api/knowledge-collections/{collection['collection_id']}",
        json={"name": "Geography notes v2", "document_ids": []},
    )
    assert updated.status_code == 200, updated.text
    assert updated.json()["collection"]["name"] == "Geography notes v2"
    assert updated.json()["collection"]["document_ids"] == []

    api.post("/api/auth/logout")
    register_workspace_user(api, "coll-intruder@example.test")
    assert api.get("/api/knowledge-collections").json()["collections"] == []
    assert api.patch(
        f"/api/knowledge-collections/{collection['collection_id']}", json={"name": "hijack"}
    ).status_code == 404
    assert api.delete(f"/api/knowledge-collections/{collection['collection_id']}").status_code == 404


def test_collection_documents_resolve_at_run_time(api) -> None:
    register_workspace_user(api, "coll-runner@example.test")
    doc_id = _upload(api)
    collection = api.post(
        "/api/knowledge-collections",
        json={"name": "QA sources", "document_ids": [doc_id]},
    ).json()["collection"]

    agent = api.post(
        "/api/agents",
        json={
            "name": "Document QA",
            "summary": "Answers questions grounded in attached documents.",
            "instructions": "Answer the question using the attached documents.",
            "capabilities": ["document-qa"],
            "visibility": "private",
        },
    ).json()["agent"]
    published = api.post(f"/api/agents/{agent['agent_id']}/publish")
    assert published.status_code == 200, published.text
    installation = api.post(
        f"/api/agents/{agent['agent_id']}/install",
        json={"version_id": published.json()["agent"]["version_id"]},
    ).json()["installation"]

    configured = api.patch(
        f"/api/installations/{installation['installation_id']}",
        json={"config": {"collection_ids": [collection["collection_id"]]}},
    )
    assert configured.status_code == 200, configured.text

    run = api.post(
        f"/api/installations/{installation['installation_id']}/runs",
        json={"task": "What does the document say about Karachi?"},
    )
    assert run.status_code == 200, run.text
    body = run.json()["run"]
    assert body["status"] == "completed", body
    assert "Karachi" in str(body.get("answer") or "")
