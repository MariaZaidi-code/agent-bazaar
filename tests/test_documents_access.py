"""U10 access tests for knowledge sources: ownership, visibility scoping and
upload validation on the real endpoints the documents view binds to."""

from __future__ import annotations

from tests.conftest import BrowserTestClient, register_workspace_user

PRIVATE_FACTS = b"The zebra ledger shows eleven units in quarantine."
SHARED_FACTS = b"The shared kiwi policy allows two guided visits per term."


def _upload(client: BrowserTestClient, name: str, data: bytes) -> dict:
    response = client.post("/api/documents", files={"file": (name, data, "text/plain")})
    assert response.status_code == 200, response.text
    return response.json()["document"]


def test_private_document_is_invisible_to_another_user(api) -> None:
    register_workspace_user(api)
    document = _upload(api, "zebra.txt", PRIVATE_FACTS)
    document_id = document["document_id"]
    assert document["visibility"] == "private"

    with BrowserTestClient(api.app) as other:
        register_workspace_user(other, email="other@example.test")

        listing = other.get("/api/documents")
        assert listing.status_code == 200
        assert all(item["document_id"] != document_id for item in listing.json()["documents"])

        # detail and indexed passages are indistinguishable from "missing"
        assert other.get(f"/api/documents/{document_id}").status_code == 404
        assert other.get(f"/api/documents/{document_id}/chunks").status_code == 404

        # passage search is scoped to documents the caller can access
        search = other.get("/api/documents/search", params={"q": "zebra"})
        assert search.status_code == 200
        assert search.json()["results"] == []

        # owner-only mutations are refused the same way
        assert other.delete(f"/api/documents/{document_id}").status_code == 404
        tags = other.put(f"/api/documents/{document_id}/tags", json={"tags": ["stolen"]})
        assert tags.status_code == 404
        visibility = other.put(
            f"/api/documents/{document_id}/visibility", json={"visibility": "public"}
        )
        assert visibility.status_code == 404

    # the owner still sees and searches their own document
    own = api.get("/api/documents")
    assert any(item["document_id"] == document_id for item in own.json()["documents"])
    own_search = api.get("/api/documents/search", params={"q": "zebra"})
    assert any(item["document_id"] == document_id for item in own_search.json()["results"])


def test_public_source_is_readable_but_not_mutable_by_strangers(api) -> None:
    register_workspace_user(api)  # registered users are workspace admins
    document = _upload(api, "shared.txt", SHARED_FACTS)
    document_id = document["document_id"]

    published = api.put(f"/api/documents/{document_id}/visibility", json={"visibility": "public"})
    assert published.status_code == 200, published.text
    assert published.json()["document"]["visibility"] == "public"

    with BrowserTestClient(api.app) as other:
        register_workspace_user(other, email="stranger@example.test")

        listing = other.get("/api/documents").json()["documents"]
        match = [item for item in listing if item["document_id"] == document_id]
        assert len(match) == 1
        # owner ids are stripped from listings; can_edit is the server's verdict
        assert match[0]["can_edit"] is False
        assert "owner_user_id" not in match[0]

        detail = other.get(f"/api/documents/{document_id}")
        assert detail.status_code == 200
        assert detail.json()["document"]["can_edit"] is False

        chunks = other.get(f"/api/documents/{document_id}/chunks")
        assert chunks.status_code == 200
        assert chunks.json()["chunks"]

        found = other.get("/api/documents/search", params={"q": "kiwi"})
        assert any(item["document_id"] == document_id for item in found.json()["results"])

        # readability does not grant mutation rights
        assert other.delete(f"/api/documents/{document_id}").status_code == 404
        tags = other.put(f"/api/documents/{document_id}/tags", json={"tags": ["mine"]})
        assert tags.status_code == 404

    # the owner keeps full control after publishing
    assert api.put(f"/api/documents/{document_id}/tags", json={"tags": ["shared"]}).status_code == 200
    assert api.get(f"/api/documents/{document_id}").json()["document"]["can_edit"] is True
    assert api.delete(f"/api/documents/{document_id}").status_code == 200


def test_upload_validation_matches_the_stated_contract(api) -> None:
    with BrowserTestClient(api.app) as guest:
        rejected = guest.post("/api/documents", files={"file": ("x.txt", b"data", "text/plain")})
        assert rejected.status_code == 401
        assert "Sign in" in rejected.json()["detail"]

    register_workspace_user(api)

    empty = api.post("/api/documents", files={"file": ("empty.txt", b"", "text/plain")})
    assert empty.status_code == 400

    oversized = api.post(
        "/api/documents",
        files={"file": ("big.txt", b"x" * (10 * 1024 * 1024 + 1), "text/plain")},
    )
    assert oversized.status_code == 413
    assert "10 MB" in oversized.json()["detail"]

    # the boundary itself is accepted, mirroring the client-side check
    boundary = api.post(
        "/api/documents",
        files={"file": ("limit.txt", b"y" * (10 * 1024 * 1024), "text/plain")},
    )
    assert boundary.status_code == 200, boundary.text
    assert boundary.json()["document"]["size_bytes"] == 10 * 1024 * 1024
