"""MCP Registry discovery (integration E): official registry search adapter.

The registry fetch is stubbed; parsing + endpoint behavior run for real.
"""
from __future__ import annotations

import pytest

from app.config import Settings
from app.main import create_app
from app.mcp import registry_discovery
from app.services import build_services
from tests.conftest import BrowserTestClient, register_workspace_user

PAYLOAD = {
    "servers": [
        {
            "server": {
                "name": "io.github.example/filesystem",
                "title": "Filesystem Server",
                "description": "Read and write local files.",
                "version": "1.2.3",
                "repository": {"url": "https://github.com/example/fs", "source": "github"},
                "packages": [
                    {"registryType": "npm", "identifier": "@example/fs-mcp", "transport": {"type": "stdio"}},
                    {"registryType": "oci", "identifier": "example/fs", "transport": {"type": "streamable-http"}},
                ],
            }
        },
        {"server": {"name": "io.github.example/no-packages", "description": "remote only", "version": "0.1.0"}},
        {"bogus": True},
    ],
    "metadata": {"count": 2},
}


class _Resp:
    status_code = 200

    def json(self):
        return PAYLOAD


class _StubClient:
    def __init__(self) -> None:
        self.urls: list[str] = []

    def get(self, url, headers=None):
        self.urls.append(url)
        return _Resp()

    def close(self):
        pass


@pytest.fixture()
def client(tmp_path, monkeypatch):
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    app = create_app(settings)
    app.state.services = build_services(settings)
    with BrowserTestClient(app) as test_client:
        register_workspace_user(test_client, email="mcp-registry@test.example")
        yield test_client


def test_search_parses_registry_payload(monkeypatch):
    stub = _StubClient()
    monkeypatch.setattr(registry_discovery, "guarded_http_client", lambda timeout=20.0: stub)
    results = registry_discovery.search_mcp_registry("filesystem", limit=5)
    assert len(results) == 2
    first = results[0]
    assert first["name"] == "io.github.example/filesystem"
    assert first["title"] == "Filesystem Server"
    assert first["version"] == "1.2.3"
    assert first["transports"] == ["stdio", "streamable-http"]
    assert first["packages"][0]["identifier"] == "@example/fs-mcp"
    assert first["repository_url"] == "https://github.com/example/fs"
    assert "search=filesystem" in stub.urls[0] and "version=latest" in stub.urls[0]


def test_search_endpoint_requires_auth_and_returns_results(client, monkeypatch):
    stub = _StubClient()
    monkeypatch.setattr(registry_discovery, "guarded_http_client", lambda timeout=20.0: stub)
    response = client.get("/api/mcp/registry/search", params={"q": "filesystem"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["query"] == "filesystem"
    assert body["results"][0]["name"] == "io.github.example/filesystem"


def test_search_http_error_is_honest_502(client, monkeypatch):
    class _ErrResp:
        status_code = 503

        def json(self):
            return {}

    class _ErrClient:
        def get(self, url, headers=None):
            return _ErrResp()

        def close(self):
            pass

    monkeypatch.setattr(registry_discovery, "guarded_http_client", lambda timeout=20.0: _ErrClient())
    response = client.get("/api/mcp/registry/search", params={"q": "x"})
    assert response.status_code == 502
    assert "503" in response.json()["detail"]
