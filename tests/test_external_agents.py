"""External A2A agent registration: SSRF guard, L1/L2 verification, API authz.

Sources harvested: ``ofeist/agentarium`` (Apache-2.0) registration model and
validators, ``zfdang/agent-registry`` (MIT) L1/L2 verification contract.

Network policy: every endpoint used here is a *literal public IP*, so
``assert_safe_endpoint_url`` never performs a DNS lookup and the suite stays
offline-safe.  HTTP is stubbed at the client boundary, so the real fetch,
redirect, size-limit and probe code paths are exercised without a socket.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from app.agents.external_registry import (
    EndpointRejected,
    assert_safe_endpoint_url,
    extract_listing,
    fetch_card,
    probe_a2a,
    verify_endpoint,
)
from tests.conftest import register_workspace_user

# A literal public address: no DNS resolution required.
PUBLIC = "https://93.184.216.34/agent"


# --- stub HTTP client ------------------------------------------------------


class _Response:
    def __init__(self, status: int, body: Any, headers: dict[str, str] | None = None) -> None:
        self.status_code = status
        self._body = body
        self.headers = headers or {}

    def json(self) -> Any:
        return self._body

    def iter_bytes(self):
        raw = self._body if isinstance(self._body, bytes) else json.dumps(self._body).encode()
        yield raw


class _Stream:
    def __init__(self, response: _Response) -> None:
        self._response = response

    def __enter__(self) -> _Response:
        return self._response

    def __exit__(self, *exc: object) -> bool:
        return False


class StubClient:
    """Client-boundary stub returning canned card/probe responses."""

    def __init__(
        self,
        card: Any = None,
        card_status: int = 200,
        probe: Any = None,
        probe_status: int = 200,
        card_bytes: bytes | None = None,
    ) -> None:
        self.card = card
        self.card_status = card_status
        self.probe = probe
        self.probe_status = probe_status
        self.card_bytes = card_bytes
        self.seen: list[str] = []

    def stream(self, method: str, url: str, headers: dict[str, str] | None = None):
        self.seen.append(url)
        if self.card_bytes is not None:
            return _Stream(_Response(self.card_status, self.card_bytes))
        return _Stream(_Response(self.card_status, self.card))

    def post(self, url: str, json: Any = None, headers: dict[str, str] | None = None) -> _Response:
        self.seen.append(url)
        return _Response(self.probe_status, self.probe)


CARD = {
    "name": "Weather Fetcher",
    "description": "Fetches a public forecast and explains it.",
    "provider": "example-org",
    "version": "1.2.0",
    "protocolVersion": "1.0",
    "skills": [{"name": "forecast", "description": "Return a forecast."}],
}


# --- L1/L2 verification ----------------------------------------------------


def test_verification_passes_with_card_and_positive_a2a_evidence() -> None:
    client = StubClient(card=CARD, probe={"jsonrpc": "2.0", "id": 1, "result": {"ok": True}})
    result = verify_endpoint(PUBLIC, client=client)
    assert result.status == "verified"
    assert result.listing["name"] == "Weather Fetcher"
    assert result.listing["capabilities"] == ["forecast"]
    assert [check.name for check in result.checks] == ["endpoint_url", "agent_card", "a2a_protocol"]
    assert all(check.passed for check in result.checks)


def test_method_not_found_does_not_pass_l2() -> None:
    """Any JSON-RPC service answers MethodNotFound; that is not A2A evidence."""
    client = StubClient(
        card=CARD,
        probe={"jsonrpc": "2.0", "id": 1, "error": {"code": -32601, "message": "Method not found"}},
    )
    result = verify_endpoint(PUBLIC, client=client)
    assert result.status == "partial"
    probe_check = next(check for check in result.checks if check.name == "a2a_protocol")
    assert probe_check.passed is False
    assert "MethodNotFound" in probe_check.detail


def test_assigned_a2a_error_code_passes_l2() -> None:
    client = StubClient(
        card=CARD,
        probe={"jsonrpc": "2.0", "id": 1, "error": {"code": -32602, "message": "Invalid params"}},
    )
    assert verify_endpoint(PUBLIC, client=client).status == "verified"


def test_missing_agent_card_rejects_the_endpoint() -> None:
    client = StubClient(card_status=404, probe={"result": {}})
    result = verify_endpoint(PUBLIC, client=client)
    assert result.status == "rejected"
    assert not result.ok
    assert any(check.name == "agent_card" and not check.passed for check in result.checks)


def test_listing_metadata_comes_from_the_card_not_the_submitter() -> None:
    listing = extract_listing(CARD, PUBLIC)
    assert listing["name"] == "Weather Fetcher"
    assert listing["provider"] == "example-org"
    assert listing["protocol_version"] == "1.0"
    # Oversized/odd skills are trimmed to something displayable.
    assert len(listing["skills"]) == 1


# --- SSRF guard ------------------------------------------------------------


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1/agent",
        "http://10.0.0.5/agent",
        "http://192.168.1.10/agent",
        "http://169.254.169.254/latest/meta-data",
        "http://[::1]/agent",
        "http://localhost/agent",
        "http://metadata.google.internal/agent",
        "ftp://93.184.216.34/agent",
        "http://user:secret@93.184.216.34/agent",
        "",
    ],
)
def test_unsafe_endpoints_are_rejected(url: str) -> None:
    with pytest.raises(EndpointRejected):
        assert_safe_endpoint_url(url)


def test_public_endpoint_is_allowed() -> None:
    assert assert_safe_endpoint_url(PUBLIC) == PUBLIC


def test_verification_rejects_an_unsafe_endpoint_without_contacting_it() -> None:
    client = StubClient(card=CARD, probe={"result": {}})
    result = verify_endpoint("http://169.254.169.254/", client=client)
    assert result.status == "rejected"
    assert client.seen == []  # never fetched


def test_redirect_to_a_private_address_is_blocked() -> None:
    client = StubClient(card_status=302, card=None)
    client.card = None
    # Emulate a 302 pointing at the metadata service.
    class Redirect(StubClient):
        def stream(self, method, url, headers=None):
            self.seen.append(url)
            return _Stream(_Response(302, b"", {"location": "http://169.254.169.254/latest"}))

    with pytest.raises(EndpointRejected):
        fetch_card(PUBLIC, client=Redirect())


def test_oversized_agent_card_is_refused() -> None:
    client = StubClient(card_bytes=b"x" * (200 * 1024))
    with pytest.raises(EndpointRejected, match="128 KiB"):
        fetch_card(PUBLIC, client=client)


def test_probe_requires_json() -> None:
    # Emulate a body that isn't valid JSON.
    class Bad(_Response):
        def json(self):
            raise ValueError("nope")

    class BadClient(StubClient):
        def post(self, url, json=None, headers=None):
            self.seen.append(url)
            return Bad(200, "not json")

    outcome = probe_a2a(PUBLIC, client=BadClient())
    assert outcome["passed"] is False
    assert "JSON" in outcome["reason"]


# --- API surface -----------------------------------------------------------


def test_guests_cannot_register_or_list(api) -> None:
    assert api.get("/api/external-agents").status_code == 401
    assert api.post("/api/external-agents", json={"endpoint": PUBLIC}).status_code == 401


def test_unsafe_endpoint_is_refused_and_not_stored(api) -> None:
    register_workspace_user(api, "ssrf@example.test")
    response = api.post("/api/external-agents", json={"endpoint": "http://127.0.0.1:8787/agent"})
    assert response.status_code == 422
    assert api.get("/api/external-agents").json()["agents"] == []


def test_endpoint_must_be_supplied(api) -> None:
    register_workspace_user(api, "empty@example.test")
    assert api.post("/api/external-agents", json={"endpoint": ""}).status_code == 422


def test_registration_stores_verified_listing_and_audits(
    api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import external_registry

    register_workspace_user(api, "reg@example.test")
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="verified",
            checks=[external_registry.VerificationCheck("agent_card", True, "Card found.")],
            listing={**external_registry.extract_listing(CARD, endpoint), "endpoint": endpoint},
        ),
    )
    response = api.post("/api/external-agents", json={"endpoint": PUBLIC})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["agent"]["name"] == "Weather Fetcher"
    assert body["agent"]["verification"] == "verified"
    assert body["verification"]["status"] == "verified"

    listed = api.get("/api/external-agents").json()["agents"]
    assert len(listed) == 1
    assert listed[0]["endpoint_url"] == PUBLIC

    audit = api.get("/api/audit").json()["entries"]
    assert any(entry.get("action") == "agent.external_registered" for entry in audit)


def test_re_submitting_the_same_endpoint_updates_one_listing(
    api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import external_registry

    register_workspace_user(api, "resubmit@example.test")
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="verified",
            checks=[],
            listing={**external_registry.extract_listing(CARD, endpoint), "endpoint": endpoint},
        ),
    )
    api.post("/api/external-agents", json={"endpoint": PUBLIC})
    changed = dict(CARD, name="Renamed Fetcher")
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="verified",
            checks=[],
            listing={**external_registry.extract_listing(changed, endpoint), "endpoint": endpoint},
        ),
    )
    api.post("/api/external-agents", json={"endpoint": PUBLIC})
    listed = api.get("/api/external-agents").json()["agents"]
    assert len(listed) == 1
    assert listed[0]["name"] == "Renamed Fetcher"


def test_failed_verification_is_reported_not_faked(
    api, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.agents import external_registry

    register_workspace_user(api, "fail@example.test")
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="rejected",
            checks=[
                external_registry.VerificationCheck("endpoint_url", True, "ok"),
                external_registry.VerificationCheck("agent_card", False, "No Agent Card published."),
            ],
        ),
    )
    response = api.post("/api/external-agents", json={"endpoint": PUBLIC})
    assert response.status_code == 422
    assert "No Agent Card published" in response.text
    assert api.get("/api/external-agents").json()["agents"] == []


def test_listings_are_workspace_scoped(api, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agents import external_registry

    register_workspace_user(api, "owner@example.test")
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="verified",
            checks=[],
            listing={**external_registry.extract_listing(CARD, endpoint), "endpoint": endpoint},
        ),
    )
    api.post("/api/external-agents", json={"endpoint": PUBLIC})
    assert len(api.get("/api/external-agents").json()["agents"]) == 1

    api.post("/api/auth/logout")
    register_workspace_user(api, "stranger@example.test")
    assert api.get("/api/external-agents").json()["agents"] == []
    assert api.delete(f"/api/external-agents/{PUBLIC}").status_code == 404


def test_owner_can_remove_a_listing(api, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.agents import external_registry

    register_workspace_user(api, "remover@example.test")
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="verified",
            checks=[],
            listing={**external_registry.extract_listing(CARD, endpoint), "endpoint": endpoint},
        ),
    )
    api.post("/api/external-agents", json={"endpoint": PUBLIC})
    from urllib.parse import quote

    removed = api.delete(f"/api/external-agents/{quote(PUBLIC, safe='')}")
    assert removed.status_code == 200, removed.text
    assert api.get("/api/external-agents").json()["agents"] == []


def test_registration_never_writes_to_the_ontology(api, monkeypatch: pytest.MonkeyPatch) -> None:
    """External listings are marketplace records; the KG stays governed."""
    from app.agents import external_registry

    register_workspace_user(api, "kg@example.test")
    before = api.get("/api/ontology").json()
    monkeypatch.setattr(
        external_registry,
        "verify_endpoint",
        lambda endpoint, client=None: external_registry.VerificationResult(
            status="verified",
            checks=[],
            listing={**external_registry.extract_listing(CARD, endpoint), "endpoint": endpoint},
        ),
    )
    api.post("/api/external-agents", json={"endpoint": PUBLIC})
    after = api.get("/api/ontology").json()
    assert [c["concept"] for c in before["concepts"]] == [c["concept"] for c in after["concepts"]]
