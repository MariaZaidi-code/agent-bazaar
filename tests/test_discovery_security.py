"""Security tests for the discovery HTTP surface (I1).

Covers the protections the integration relies on:

- ``POST /api/discovery/upload``: path-traversal filenames, empty payload, >10 MB payload.
- ``POST /api/discovery/autodetect``: missing URL, non-HTTPS targets, loopback /
  link-local / internal targets, embedded credentials or query strings, and the
  honest 404 when no OpenAPI document exists.
- Autodetection never follows redirects (redirect-based SSRF bypass).
- A VERIFIED definition is promoted into the executable ``ProviderRegistry``.
"""

from __future__ import annotations

import json
import socket
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

import app.config as app_config
from app.config import Settings
from app.discovery.api import register_discovery_routes
from app.discovery.service import ProviderState
from app.services import AppServices, build_services

# A public IPv4 literal: ``socket.gethostbyname`` answers for numeric hosts
# without issuing a DNS query, so these tests never touch the network.
PUBLIC_HOST = "93.184.216.34"

SAMPLE_OPENAPI = {
    "openapi": "3.0.0",
    "info": {
        "title": "Security Probe API",
        "version": "1.0.0",
        "description": "A small API used to exercise discovery security controls",
    },
    "servers": [{"url": "https://security-probe.example.com"}],
    "paths": {
        "/probe/query": {
            "get": {
                "operationId": "probeQuery",
                "summary": "Run a probe query",
                "description": "Searches the probe dataset",
                "parameters": [
                    {
                        "name": "q",
                        "in": "query",
                        "required": True,
                        "schema": {"type": "string"},
                        "description": "The query string",
                    }
                ],
                "responses": {
                    "200": {
                        "description": "Successful response",
                        "content": {
                            "application/json": {
                                "schema": {
                                    "type": "object",
                                    "properties": {"results": {"type": "array", "items": {"type": "string"}}},
                                }
                            }
                        },
                    }
                },
            }
        }
    },
}


@pytest.fixture
def discovery_env(settings: Settings) -> tuple[TestClient, AppServices]:
    """A bare app exposing only the discovery routes, wired like ``main.py``."""
    app = FastAPI()
    services = build_services(settings)
    register_discovery_routes(
        app,
        staging=services.discovery,
        mapper=services.mapper,
        store=services.graph,
        retriever=services.retriever,
        auditor=services.auditor,
        provider_registry=services.providers,
        settings=services.settings,
    )
    return TestClient(app, raise_server_exceptions=True), services


@pytest.fixture
def client(discovery_env: tuple[TestClient, AppServices]) -> TestClient:
    return discovery_env[0]


@pytest.fixture
def services(discovery_env: tuple[TestClient, AppServices]) -> AppServices:
    return discovery_env[1]


# ---------------------------------------------------------------------------
# Upload validation
# ---------------------------------------------------------------------------


def test_upload_strips_path_traversal_from_filename(
    client: TestClient, services: AppServices, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / "base"
    monkeypatch.setattr(app_config, "BASE_DIR", base)

    response = client.post(
        "/api/discovery/upload",
        files={"file": ("../../../evil.yaml", b"just some plain text", "text/yaml")},
    )
    assert response.status_code == 200, response.text
    payload = response.json()

    # The traversal components never survive into the stored name.
    assert payload["uploaded"] == "evil.yaml"
    assert ".." not in payload["uploaded"]
    assert "/" not in payload["uploaded"]

    uploads = services.settings.runtime_dir / "specs" / "uploads"
    stored = [path for path in uploads.rglob("*") if path.is_file()]
    assert stored, "the upload should have been written somewhere"
    # Everything that was written stayed inside the uploads directory.
    assert all(path.parent == uploads for path in stored), stored
    assert not (base / "data" / "evil.yaml").exists()
    assert not (base / "evil.yaml").exists()


def test_upload_rejects_empty_file(client: TestClient, tmp_path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(app_config, "BASE_DIR", tmp_path / "base")

    response = client.post("/api/discovery/upload", files={"file": ("empty.yaml", b"", "text/yaml")})
    assert response.status_code == 400, response.text
    assert "empty" in response.json()["detail"].lower()


def test_upload_rejects_file_over_10mb(
    client: TestClient, services: AppServices, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    base = tmp_path / "base"
    monkeypatch.setattr(app_config, "BASE_DIR", base)

    oversized = b"x" * (10 * 1024 * 1024 + 1)
    response = client.post("/api/discovery/upload", files={"file": ("huge.yaml", oversized, "text/yaml")})
    assert response.status_code == 413, response.text

    uploads = services.settings.runtime_dir / "specs" / "uploads"
    assert not uploads.exists() or not any(uploads.iterdir()), "oversized uploads must not be persisted"


# ---------------------------------------------------------------------------
# Autodetect SSRF protections
# ---------------------------------------------------------------------------


def test_autodetect_requires_a_url(client: TestClient) -> None:
    response = client.post("/api/discovery/autodetect", json={})
    assert response.status_code == 422, response.text


def test_autodetect_rejects_non_https_target(client: TestClient) -> None:
    response = client.post("/api/discovery/autodetect", json={"url": f"http://{PUBLIC_HOST}/api"})
    assert response.status_code == 400, response.text
    assert "HTTPS" in response.json()["detail"]


@pytest.mark.parametrize(
    "target",
    [
        "https://localhost/api",
        "https://127.0.0.1/api",
        "https://169.254.169.254/latest/meta-data",
        "https://metadata.internal/api",
    ],
)
def test_autodetect_rejects_private_targets(client: TestClient, target: str) -> None:
    response = client.post("/api/discovery/autodetect", json={"url": target})
    assert response.status_code == 400, response.text
    assert "not allowed" in response.json()["detail"]


@pytest.mark.parametrize(
    "target",
    [
        f"https://user:pass@{PUBLIC_HOST}/api",
        f"https://{PUBLIC_HOST}/api?token=secret",
    ],
)
def test_autodetect_rejects_credentials_and_query_strings(client: TestClient, target: str) -> None:
    response = client.post("/api/discovery/autodetect", json={"url": target})
    assert response.status_code == 400, response.text
    assert "credentials or query parameters" in response.json()["detail"]


class _FakeResponse:
    def __init__(self, status_code: int, body: bytes, headers: dict[str, str]) -> None:
        self.status_code = status_code
        self.headers = headers
        self._body = body

    async def aiter_bytes(self):
        yield self._body


class _FakeStream:
    def __init__(self, response: _FakeResponse) -> None:
        self._response = response

    async def __aenter__(self) -> _FakeResponse:
        return self._response

    async def __aexit__(self, *exc: Any) -> bool:
        return False


def _fake_httpx(records: list, status_code: int = 404, body: bytes = b"", headers: dict[str, str] | None = None):
    """Build a stand-in for ``app.discovery.api.httpx`` with a recording client."""
    response_headers = dict(headers or {})

    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.kwargs = kwargs
            self.requests: list[str] = []
            records.append(self)

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, *exc: Any) -> bool:
            return False

        def stream(self, method: str, url: str, headers: dict[str, str] | None = None) -> _FakeStream:
            self.requests.append(str(url))
            return _FakeStream(_FakeResponse(status_code, body, response_headers))

    return type("FakeHttpx", (), {"AsyncClient": _FakeAsyncClient})


@pytest.fixture
def no_dns(monkeypatch: pytest.MonkeyPatch) -> None:
    """Resolve every hostname to a public address so no DNS query is made."""
    monkeypatch.setattr(socket, "gethostbyname", lambda host: PUBLIC_HOST)


def test_autodetect_returns_404_when_no_spec_exists(
    client: TestClient, no_dns: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    records: list = []
    monkeypatch.setattr("app.discovery.api.httpx", _fake_httpx(records, status_code=404))

    response = client.post("/api/discovery/autodetect", json={"url": f"https://{PUBLIC_HOST}/api"})
    assert response.status_code == 404, response.text
    assert "No OpenAPI specification" in response.json()["detail"]
    assert records and records[0].requests, "the probe should have attempted candidate paths"


def test_autodetect_never_follows_redirects(
    client: TestClient, no_dns: None, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A 302 to an internal host must not be followed (redirect SSRF bypass)."""
    records: list = []
    fake = _fake_httpx(
        records,
        status_code=302,
        headers={"location": "https://169.254.169.254/steal"},
    )
    monkeypatch.setattr("app.discovery.api.httpx", fake)

    response = client.post("/api/discovery/autodetect", json={"url": f"https://{PUBLIC_HOST}/api"})
    # Nothing usable was served, so the endpoint reports the honest miss.
    assert response.status_code == 404, response.text

    assert records, "the probe client should have been constructed"
    assert records[0].kwargs.get("follow_redirects") is False
    # The redirect target was never requested.
    assert all("169.254.169.254" not in url for url in records[0].requests), records[0].requests


# ---------------------------------------------------------------------------
# Verified providers become executable
# ---------------------------------------------------------------------------


def test_verified_definition_promotes_into_provider_registry(services: AppServices) -> None:
    staging = services.discovery
    assert staging is not None

    svc = staging._service
    definition = svc.discover(json.dumps(SAMPLE_OPENAPI).encode(), source="security-promote", existing_tools=[])
    svc.stage(definition)
    staging.register(definition)
    # Staged definitions are not executable yet.
    assert services.providers.by_tool(definition.tool_id) is None

    verified = svc.verify(definition, checks=["manual verification"])
    staging.register(verified)

    assert staging.get(verified.tool_id).state == ProviderState.VERIFIED
    provider = services.providers.by_tool(verified.tool_id)
    assert provider is not None, "verified definition was not promoted into the ProviderRegistry"
    assert provider.tool_id == verified.tool_id
    assert provider.spec.base_url == "https://security-probe.example.com"
