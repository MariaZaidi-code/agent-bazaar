"""OpenAPI ingestion (integration E): definition != connection != tool.

Discovery parsers run against stubbed catalogs; import/validate/convert run
against the real app with a MockTransport standing in for the target API.
No test touches the network.
"""
from __future__ import annotations

import json

import httpx
import pytest

from app import openapi_ingest
from app.config import Settings
from app.main import create_app
from app.openapi_ingest import parse_spec
from app.services import build_services
from tests.conftest import BrowserTestClient, register_workspace_user

KEYLESS_SPEC = {
    "openapi": "3.0.0",
    "info": {"title": "Weather Fixture API", "version": "1.2.0", "description": "Fixture weather"},
    "servers": [{"url": "https://api.example.test"}],
    "paths": {
        "/v1/forecast": {
            "get": {
                "operationId": "getForecast",
                "summary": "Current forecast",
                "parameters": [
                    {"name": "latitude", "in": "query", "required": True, "schema": {"type": "number"}},
                    {"name": "longitude", "in": "query", "required": True, "schema": {"type": "number"}},
                ],
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}

KEYED_SPEC = {
    "openapi": "3.0.0",
    "info": {"title": "Keyed Fixture API", "version": "2.0.0"},
    "servers": [{"url": "https://api.example.test"}],
    "security": [{"ApiKeyAuth": []}],
    "components": {
        "securitySchemes": {
            "ApiKeyAuth": {"type": "apiKey", "name": "X-API-Key", "in": "header"}
        }
    },
    "paths": {
        "/v1/data": {
            "get": {
                "operationId": "getData",
                "parameters": [],
                "responses": {"200": {"description": "ok"}},
            }
        }
    },
}


class _StubSyncResponse:
    def __init__(self, body: bytes, status: int = 200) -> None:
        self.status_code = status
        self._body = body

    def iter_bytes(self):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class _StubSyncClient:
    """Minimal httpx.Client stand-in serving canned bodies by URL substring."""

    def __init__(self, routes: dict[str, bytes]) -> None:
        self.routes = routes
        self.requested: list[str] = []

    def stream(self, method, url, headers=None):
        self.requested.append(str(url))
        for needle, body in self.routes.items():
            if needle in str(url):
                return _StubSyncResponse(body)
        return _StubSyncResponse(b"not found", status=404)

    def close(self):
        pass


def _install_fetch_stub(monkeypatch, routes: dict[str, bytes]):
    client = _StubSyncClient(routes)
    monkeypatch.setattr(openapi_ingest, "_guarded_client", lambda timeout=20.0: client)
    return client


@pytest.fixture()
def client(tmp_path, monkeypatch):
    settings = Settings(offline_mode=False, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    app = create_app(settings)
    app.state.services = build_services(settings)
    with BrowserTestClient(app) as test_client:
        register_workspace_user(test_client, email="openapi-ingest@test.example")
        yield test_client


def _import(client, url: str) -> dict:
    created = client.post("/api/api-specs/import", json={"url": url})
    assert created.status_code == 200, created.text
    return created.json()["spec"]


def _mock_transport(monkeypatch, handler):
    import app.providers.openapi_tool as openapi_tool

    def factory(timeout: float):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler))

    monkeypatch.setattr(openapi_tool, "_default_client_factory", factory)


# --------------------------------------------------------------------- unit


def test_parse_spec_extracts_operations_and_security():
    parsed = parse_spec(KEYED_SPEC)
    assert parsed["title"] == "Keyed Fixture API"
    assert parsed["security"]["required"] is True
    assert parsed["security"]["schemes"]["ApiKeyAuth"]["in"] == "header"
    assert parsed["operations"][0]["operation_id"] == "getData"
    keyless = parse_spec(KEYLESS_SPEC)
    params = {p["name"]: p for p in keyless["operations"][0]["parameters"]}
    assert params["latitude"]["required"] is True and params["latitude"]["schema"]["type"] == "number"


# -------------------------------------------------------------------- import


def test_import_creates_definition_not_connection(client, monkeypatch):
    _install_fetch_stub(monkeypatch, {"spec.json": json.dumps(KEYLESS_SPEC).encode()})
    spec = _import(client, "https://93.184.216.34/spec.json")
    assert spec["state"] == "imported"
    assert spec["title"] == "Weather Fixture API"
    assert spec["operations"][0]["operation_id"] == "getForecast"
    assert spec["credential_configured"] is False


def test_import_rejects_non_openapi_document(client, monkeypatch):
    _install_fetch_stub(monkeypatch, {"spec.json": b'{"hello": "world"}'})
    response = client.post("/api/api-specs/import", json={"url": "https://93.184.216.34/spec.json"})
    assert response.status_code == 422
    assert "not an OpenAPI" in response.json()["detail"]


def test_convert_requires_connected_state(client, monkeypatch):
    _install_fetch_stub(monkeypatch, {"spec.json": json.dumps(KEYLESS_SPEC).encode()})
    spec = _import(client, "https://93.184.216.34/spec.json")
    response = client.post(f"/api/api-specs/{spec['spec_id']}/operations/getForecast/tool", json={})
    assert response.status_code == 409


# ------------------------------------------------------- validate + execute


def test_validate_keyless_connects_then_convert_and_run(client, monkeypatch):
    _install_fetch_stub(monkeypatch, {"spec.json": json.dumps(KEYLESS_SPEC).encode()})
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["url"] = str(request.url)
        seen["method"] = request.method
        return httpx.Response(200, json={"temperature": 21.5, "unit": "celsius"})

    _mock_transport(monkeypatch, handler)
    spec = _import(client, "https://93.184.216.34/spec.json")

    validated = client.post(
        f"/api/api-specs/{spec['spec_id']}/validate",
        json={"params": {"latitude": 31.52, "longitude": 74.36}},
    )
    assert validated.status_code == 200, validated.text
    assert validated.json()["spec"]["state"] == "connected"
    assert seen["method"] == "GET" and "latitude=31.52" in seen["url"]

    converted = client.post(
        f"/api/api-specs/{spec['spec_id']}/operations/getForecast/tool",
        json={"name": "Fixture forecast", "default_params": {"latitude": 31.52, "longitude": 74.36}},
    )
    assert converted.status_code == 200, converted.text
    tool = converted.json()["tool"]
    assert tool["operation_tool_id"].startswith(f"openapi:{spec['spec_id']}:")
    assert tool["tool_id"].startswith("wst_")

    workflow = client.post(
        "/api/workflows/graph",
        json={
            "name": "OpenAPI tool run",
            "graph": {
                "nodes": [
                    {"id": "in", "type": "input", "depends_on": []},
                    {"id": "wx", "type": "tool", "depends_on": ["in"],
                     "config": {"tool_id": tool["tool_id"], "params": {}}},
                    {"id": "out", "type": "output", "depends_on": ["wx"]},
                ]
            },
        },
    )
    assert workflow.status_code == 200, workflow.text
    workflow_id = workflow.json()["workflow"]["workflow_id"]
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": "weather please"})
    assert ran.status_code == 200, ran.text
    steps = {s["step_id"]: s for s in ran.json()["run"]["steps"]}
    assert steps["wx"]["status"] == "completed", steps["wx"]
    assert steps["wx"]["output"]["data"]["result"] == {"temperature": 21.5, "unit": "celsius"}


def test_validate_failure_stays_imported(client, monkeypatch):
    _install_fetch_stub(monkeypatch, {"spec.json": json.dumps(KEYLESS_SPEC).encode()})
    _mock_transport(monkeypatch, lambda request: httpx.Response(500, json={"error": "down"}))
    spec = _import(client, "https://93.184.216.34/spec.json")
    validated = client.post(
        f"/api/api-specs/{spec['spec_id']}/validate",
        json={"params": {"latitude": 1, "longitude": 2}},
    )
    body = validated.json()["spec"]
    assert body["state"] == "imported"
    assert body["validation"]["ok"] is False
    assert body["validation"]["status_code"] == 500


def test_credential_is_encrypted_and_sent_as_header(client, monkeypatch):
    _install_fetch_stub(monkeypatch, {"spec.json": json.dumps(KEYED_SPEC).encode()})
    seen: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        seen["api_key"] = request.headers.get("x-api-key")
        return httpx.Response(200, json={"secret_data": 42})

    _mock_transport(monkeypatch, handler)
    spec = _import(client, "https://93.184.216.34/spec.json")

    saved = client.post(f"/api/api-specs/{spec['spec_id']}/credential", json={"key": "sk-test-1234"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["spec"]["credential_configured"] is True
    assert "sk-test-1234" not in saved.text

    executed = client.post(
        f"/api/api-specs/{spec['spec_id']}/execute",
        json={"operation_id": "getData", "params": {}},
    )
    assert executed.status_code == 200, executed.text
    assert executed.json()["ok"] is True
    assert executed.json()["data"] == {"secret_data": 42}
    assert seen["api_key"] == "sk-test-1234"


def test_execute_without_credential_fails_honestly(client, monkeypatch):
    _install_fetch_stub(monkeypatch, {"spec.json": json.dumps(KEYED_SPEC).encode()})
    _mock_transport(monkeypatch, lambda request: httpx.Response(200, json={}))
    spec = _import(client, "https://93.184.216.34/spec.json")
    executed = client.post(
        f"/api/api-specs/{spec['spec_id']}/execute",
        json={"operation_id": "getData", "params": {}},
    )
    assert executed.json()["ok"] is False
    assert "credential" in executed.json()["error"]


# ---------------------------------------------------------------- discovery


def test_discovery_apis_guru_parsing(client, monkeypatch):
    listing = {
        "acme.com:weather": {
            "preferredVersion": "1.0",
            "versions": {
                "1.0": {
                    "info": {"title": "Acme Weather", "description": "rain checks"},
                    "swaggerUrl": "https://api.apis.guru/v2/specs/acme.com/weather/1.0/openapi.json",
                }
            },
        },
        "acme.com:stocks": {
            "preferredVersion": "2.0",
            "versions": {"2.0": {"info": {"title": "Acme Stocks"}, "swaggerUrl": "https://x.test/s.json"}},
        },
    }
    _install_fetch_stub(monkeypatch, {"list.json": json.dumps(listing).encode()})
    response = client.get("/api/api-specs/search", params={"source": "apis-guru", "q": "weather"})
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [r["ref"] for r in results] == ["acme.com:weather"]
    assert results[0]["spec_url"].endswith("/openapi.json")


def test_discovery_jentic_parsing(client, monkeypatch):
    readme = (
        "| Vendor | APIs |\n"
        "|--------|------|\n"
        "| [open-meteo.com](../../../../apis/openapi/open-meteo.com) | [main](../../../../apis/openapi/open-meteo.com/main) |\n"
        "| [other.example](../../../../apis/openapi/other.example) | [things](../../../../apis/openapi/other.example/things) |\n"
    )
    contents = json.dumps([{"name": "1.0", "type": "dir"}, {"name": "meta.json", "type": "file"}]).encode()
    _install_fetch_stub(monkeypatch, {"README.md": readme.encode(), "contents": contents})
    response = client.get("/api/api-specs/search", params={"source": "jentic", "q": "open-meteo"})
    assert response.status_code == 200, response.text
    results = response.json()["results"]
    assert [r["ref"] for r in results] == ["open-meteo.com/main"]
    assert results[0]["spec_url"] == (
        "https://raw.githubusercontent.com/jentic/jentic-public-apis/refs/heads/main/"
        "apis/openapi/open-meteo.com/main/1.0/openapi.json"
    )


# ------------------------------------------------------- capability mapping


def test_operation_maps_to_ontology_capability_concept():
    from app.providers.openapi_tool import build_operation_spec, map_operation_capability

    operation = {
        "operation_id": "get_v1_forecast",
        "method": "GET",
        "path": "/v1/forecast",
        "summary": "Forecast weather data",
        "parameters": [
            {"name": "latitude", "in": "query", "required": True, "schema": {"type": "number"}},
            {"name": "longitude", "in": "query", "required": True, "schema": {"type": "number"}},
        ],
        "request_body": {"required": False, "content": {}},
        "responses": {},
    }
    concepts = ["GetWeatherForecast", "GetCryptoPrice", "GeocodeLocation"]
    assert map_operation_capability(operation, concepts) == "GetWeatherForecast"

    spec_row = {
        "spec_id": "apispec_map",
        "title": "Open-Meteo APIs",
        "spec_url": "https://x.test/spec.json",
        "source": "jentic",
        "servers": [{"url": "https://api.open-meteo.com"}],
    }
    spec = build_operation_spec(spec_row, operation, concepts)
    assert spec.capability == "GetWeatherForecast"
    assert "ontology:GetWeatherForecast" in spec.keywords


def test_operation_without_concept_match_stays_unmapped():
    from app.providers.openapi_tool import map_operation_capability

    operation = {"operation_id": "frobnicate_widgets", "summary": "", "path": "/x", "parameters": []}
    assert map_operation_capability(operation, ["GetWeatherForecast"]) == "frobnicate_widgets"


def test_converted_spec_uses_real_ontology_concepts(services):
    """Converted ops must pass ontology validation (no Parameter/Result stubs)."""
    from app.providers.openapi_tool import build_operation_spec

    operation = {
        "operation_id": "get_v1_forecast",
        "method": "GET",
        "path": "/v1/forecast",
        "summary": "Forecast weather data",
        "parameters": [
            {"name": "latitude", "in": "query", "required": True, "schema": {"type": "number"}},
            {"name": "longitude", "in": "query", "required": True, "schema": {"type": "number"}},
        ],
        "request_body": {"required": False, "content": {}},
        "responses": {},
    }
    spec_row = {
        "spec_id": "apispec_map",
        "title": "Open-Meteo APIs",
        "spec_url": "https://x.test/spec.json",
        "source": "jentic",
        "servers": [{"url": "https://api.open-meteo.com"}],
    }
    spec = build_operation_spec(spec_row, operation, ["GetWeatherForecast"], ontology=services.ontology)
    assert spec.capability == "GetWeatherForecast"
    concepts = {item.concept for item in spec.inputs}
    assert concepts == {"Coordinates"}, concepts
    assert [o.concept for o in spec.outputs] == ["Temperature"]
    assert services.ontology.validate_tool(spec) == []


# ------------------------------------------------------------- provider unit


async def test_openapi_provider_offline_mode_is_honest_error(tmp_path):
    from app.providers.openapi_tool import build_operation_provider

    class _Providers:
        settings = Settings(offline_mode=True, runtime_dir=tmp_path / "r")
        cache = None

    class _Platform:
        def api_key_value(self, user_id, provider):
            return None

    spec_row = {
        "spec_id": "apispec_x",
        "title": "Weather Fixture API",
        "spec_url": "https://93.184.216.34/spec.json",
        "source": "url",
        "owner_user_id": "u1",
        "servers": [{"url": "https://api.example.test"}],
        "security": {"schemes": {}, "required": False},
        "operations": KEYLESS_SPEC["paths"]["/v1/forecast"]["get"] and [
            {"operation_id": "getForecast", "method": "GET", "path": "/v1/forecast",
             "parameters": [{"name": "latitude", "in": "query", "required": True, "schema": {"type": "number"}}],
             "request_body": {"required": False, "content": {}}, "responses": {}}
        ],
    }
    provider = build_operation_provider(_Providers(), _Platform(), spec_row, spec_row["operations"][0])
    response = await provider.call({"latitude": 1, "longitude": 2})
    assert response.status == "error"
    assert "Offline mode" in (response.error or "")


def test_apis_guru_preferred_resolves_current_and_legacy_shapes() -> None:
    current = {"preferred": "v1", "versions": {"v1": {"swaggerUrl": "https://example.test/spec.json"}}}
    version, entry = openapi_ingest._apis_guru_preferred(current)
    assert version == "v1"
    assert entry["swaggerUrl"] == "https://example.test/spec.json"

    legacy = {"preferredVersion": "v2", "versions": {"v1": {}, "v2": {"swaggerUrl": "https://example.test/v2.json"}}}
    version, entry = openapi_ingest._apis_guru_preferred(legacy)
    assert version == "v2"
    assert entry["swaggerUrl"] == "https://example.test/v2.json"

    # Live index entries whose preferred key points nowhere still resolve.
    fallback = {"versions": {"v1": {"swaggerUrl": "https://example.test/v1.json"}}}
    version, entry = openapi_ingest._apis_guru_preferred(fallback)
    assert version == "v1"
    assert entry["swaggerUrl"] == "https://example.test/v1.json"
