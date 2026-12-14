"""OpenAPI discovery, ingestion and execution (integration E).

Adapters over two public specification catalogs (both CC0-1.0):
  * APIs.guru (``api.apis.guru/v2``) — provider/API index, cached to
    ``runtime_dir/apis_guru_list.json`` (24h TTL) so search never re-downloads
    the multi-megabyte list document on the hot path.
  * Jentic Public APIs (``jentic/jentic-public-apis``) — per-letter Markdown
    index tables (``index/apis/openapi/{L}/README.md``) linking
    ``apis/openapi/{vendor}/{api}/{version}/openapi.json`` raw specs.

A document fetched here is only a DEFINITION. Connection state is earned by
validating a real operation call (see ``platform`` api_specs.state), and an
executable tool exists only after explicit conversion — the three states are
kept separate end to end. All fetches go through the SSRF-guarded clients in
``app.agents.external_registry`` / ``app.a2a.sdk_client``.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import yaml

from app.agents.external_registry import assert_safe_endpoint_url, guarded_http_client

__all__ = [
    "APIS_GURU_BASE",
    "JENTIC_RAW",
    "OpenApiError",
    "default_params_for",
    "discover_apis_guru",
    "discover_jentic",
    "execute_operation",
    "fetch_spec_document",
    "parse_spec",
    "pick_validation_operation",
]

APIS_GURU_BASE = "https://api.apis.guru/v2"
JENTIC_RAW = "https://raw.githubusercontent.com/jentic/jentic-public-apis/refs/heads/main"
JENTIC_API = "https://api.github.com/repos/jentic/jentic-public-apis/contents"
SPEC_FETCH_LIMIT_BYTES = 5_000_000
# The APIs.guru index document itself is far larger than a single spec; it is
# fetched at most once per cache TTL and filtered locally, so it gets its own
# bound instead of the 5 MB per-spec limit (which the live index now exceeds).
LIST_FETCH_LIMIT_BYTES = 32_000_000
HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options")

_LIST_CACHE_TTL_SECONDS = 24 * 3600


class OpenApiError(ValueError):
    """An OpenAPI discovery/ingest/execution failure (always surfaced honestly)."""


def _guarded_client(timeout: float = 20.0) -> Any:
    return guarded_http_client(timeout)


# --------------------------------------------------------------------- fetch


def _get_text(url: str, *, timeout: float = 20.0, client_factory: Any = None, limit: int = SPEC_FETCH_LIMIT_BYTES) -> str:
    target = assert_safe_endpoint_url(url)
    factory = client_factory or _guarded_client
    client = factory(timeout)
    owns = client_factory is None
    try:
        chunks: list[bytes] = []
        size = 0
        with client.stream("GET", target, headers={"Accept": "application/json, text/plain, */*"}) as response:
            if response.status_code != 200:
                raise OpenApiError(f"GET {target} returned HTTP {response.status_code}.")
            for chunk in response.iter_bytes():
                size += len(chunk)
                if size > limit:
                    raise OpenApiError(f"Document at {target} exceeds the {limit}-byte ingest limit.")
                chunks.append(chunk)
        return b"".join(chunks).decode("utf-8", "replace")
    finally:
        if owns:
            client.close()


def _get_json(url: str, *, timeout: float = 20.0, client_factory: Any = None, limit: int = SPEC_FETCH_LIMIT_BYTES) -> Any:
    text = _get_text(url, timeout=timeout, client_factory=client_factory, limit=limit)
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise OpenApiError(f"Response from {url} was not valid JSON.") from exc


# ----------------------------------------------------------------- discovery


def _apis_guru_list(runtime_dir: Path | None, *, client_factory: Any = None) -> dict[str, Any]:
    cache_path = (runtime_dir / "apis_guru_list.json") if runtime_dir else None
    if cache_path is not None and cache_path.exists():
        try:
            if time.time() - cache_path.stat().st_mtime < _LIST_CACHE_TTL_SECONDS:
                data = json.loads(cache_path.read_text(encoding="utf-8"))
                if isinstance(data, dict) and data:
                    return data
        except (OSError, json.JSONDecodeError):
            pass
    data = _get_json(f"{APIS_GURU_BASE}/list.json", timeout=60.0, client_factory=client_factory, limit=LIST_FETCH_LIMIT_BYTES)
    if not isinstance(data, dict):
        raise OpenApiError("APIs.guru list document was not a JSON object.")
    if cache_path is not None:
        try:
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(json.dumps(data), encoding="utf-8")
        except OSError:
            pass  # cache is best-effort; search still works this once
    return data


def _apis_guru_preferred(entry: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    """Resolve an APIs.guru entry's preferred version entry.

    Current list documents use ``preferred``; older ones used
    ``preferredVersion``. Fall back to the first sorted version so entries
    in either shape still resolve a specification URL.
    """
    versions = entry.get("versions") or {}
    preferred = str(entry.get("preferredVersion") or entry.get("preferred") or "")
    if preferred not in versions:
        preferred = sorted(versions)[0] if versions else ""
    return preferred, (versions.get(preferred) or {})


def discover_apis_guru(
    query: str,
    limit: int = 10,
    *,
    runtime_dir: Path | None = None,
    client_factory: Any = None,
) -> list[dict[str, Any]]:
    """Search the APIs.guru index by provider/API/title substring."""
    needle = query.strip().lower()
    if not needle:
        raise OpenApiError("Search text is required.")
    listing = _apis_guru_list(runtime_dir, client_factory=client_factory)
    results: list[dict[str, Any]] = []
    for ref in sorted(listing):
        entry = listing.get(ref) or {}
        preferred, version_entry = _apis_guru_preferred(entry)
        info = version_entry.get("info") or {}
        title = str(info.get("title") or ref)
        haystack = f"{ref} {title} {info.get('description', '')}".lower()
        if needle not in haystack:
            continue
        spec_url = str(version_entry.get("swaggerUrl") or "")
        results.append(
            {
                "source": "apis-guru",
                "ref": ref,
                "title": title,
                "version": preferred,
                "description": str(info.get("description") or "")[:300],
                "spec_url": spec_url,
            }
        )
        if len(results) >= limit:
            break
    return results


_JENTIC_LINK = re.compile(r"\[([^\]]*)\]\(([^)]+)\)")


def _jentic_index_letter(query: str) -> str:
    for char in query.strip():
        if char.isalpha():
            return char.upper()
        if char.isdigit():
            return char
    return "A"


def _jentic_spec_url(vendor: str, api_name: str, version: str) -> str:
    return f"{JENTIC_RAW}/apis/openapi/{quote(vendor, safe='.-')}/{quote(api_name, safe='.-')}/{quote(version, safe='.-')}/openapi.json"


def _jentic_first_version(vendor: str, api_name: str, *, client_factory: Any = None) -> str:
    data = _get_json(
        f"{JENTIC_API}/apis/openapi/{quote(vendor, safe='.-')}/{quote(api_name, safe='.-')}",
        timeout=20.0,
        client_factory=client_factory,
    )
    if isinstance(data, list):
        for item in data:
            if isinstance(item, dict) and item.get("type") == "dir":
                return str(item.get("name") or "")
    raise OpenApiError(f"No version directory found for Jentic API {vendor}/{api_name}.")


def discover_jentic(
    query: str,
    limit: int = 10,
    *,
    client_factory: Any = None,
) -> list[dict[str, Any]]:
    """Search the Jentic per-letter index README (vendor/api Markdown links)."""
    needle = query.strip().lower()
    if not needle:
        raise OpenApiError("Search text is required.")
    letter = _jentic_index_letter(query)
    text = _get_text(
        f"{JENTIC_RAW}/index/apis/openapi/{letter}/README.md",
        timeout=30.0,
        client_factory=client_factory,
    )
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for line in text.splitlines():
        links = [
            (label.strip(), target.strip())
            for label, target in _JENTIC_LINK.findall(line)
        ]
        api_links = [
            target
            for _label, target in links
            if "/apis/openapi/" in target and target.count("/") >= 3
        ]
        for target in api_links:
            rel = target.split("/apis/openapi/", 1)[1].strip("/")
            parts = [p for p in rel.split("/") if p]
            if len(parts) < 2:
                continue
            vendor, api_name = parts[0], parts[1]
            ref = f"{vendor}/{api_name}"
            if ref in seen or needle not in ref.lower():
                continue
            seen.add(ref)
            version = _jentic_first_version(vendor, api_name, client_factory=client_factory)
            results.append(
                {
                    "source": "jentic",
                    "ref": ref,
                    "title": f"{vendor} {api_name}",
                    "version": version,
                    "description": "",
                    "spec_url": _jentic_spec_url(vendor, api_name, version),
                }
            )
            if len(results) >= limit:
                return results
    return results


# --------------------------------------------------------------------- parse


def fetch_spec_document(url: str, *, client_factory: Any = None) -> dict[str, Any]:
    """Fetch and parse an OpenAPI/Swagger document (JSON or YAML) with SSRF guard."""
    text = _get_text(url, timeout=30.0, client_factory=client_factory)
    document: Any = None
    try:
        document = json.loads(text)
    except json.JSONDecodeError:
        try:
            document = yaml.safe_load(text)
        except yaml.YAMLError as exc:
            raise OpenApiError(f"Document at {url} is neither valid JSON nor YAML.") from exc
    if not isinstance(document, dict) or not ("openapi" in document or "swagger" in document):
        raise OpenApiError("The fetched document is not an OpenAPI/Swagger specification.")
    if not isinstance(document.get("paths"), dict) or not document.get("paths"):
        raise OpenApiError("The specification declares no paths/operations.")
    return document


def _resolve_ref(document: dict[str, Any], node: Any) -> Any:
    seen = 0
    while isinstance(node, dict) and "$ref" in node and seen < 8:
        ref = str(node.get("$ref") or "")
        if not ref.startswith("#/"):
            return node
        target: Any = document
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                return node
            target = target[part]
        node = target
        seen += 1
    return node


def _schema_summary(document: dict[str, Any], schema: Any) -> dict[str, Any]:
    resolved = _resolve_ref(document, schema)
    if not isinstance(resolved, dict):
        return {}
    summary: dict[str, Any] = {}
    for key in ("type", "format", "default", "example", "enum"):
        if key in resolved:
            summary[key] = resolved[key]
    properties = resolved.get("properties")
    if isinstance(properties, dict):
        summary["properties"] = {
            name: _schema_summary(document, prop) for name, prop in list(properties.items())[:24]
        }
    if "items" in resolved:
        summary["items"] = _schema_summary(document, resolved.get("items"))
    return summary


def _slug(text: str) -> str:
    return re.sub(r"[^a-zA-Z0-9]+", "_", text).strip("_").lower() or "operation"


def parse_spec(document: dict[str, Any]) -> dict[str, Any]:
    """Extract definition model: info / servers / security / operations."""
    info = document.get("info") if isinstance(document.get("info"), dict) else {}
    servers = []
    for server in document.get("servers") or []:
        if isinstance(server, dict) and server.get("url"):
            servers.append({"url": str(server["url"]), "description": str(server.get("description") or "")})
    components = document.get("components") if isinstance(document.get("components"), dict) else {}
    schemes_raw = components.get("securitySchemes") if isinstance(components.get("securitySchemes"), dict) else {}
    schemes: dict[str, Any] = {}
    for name, scheme in (schemes_raw or {}).items():
        resolved = _resolve_ref(document, scheme)
        if isinstance(resolved, dict):
            schemes[str(name)] = {
                "type": str(resolved.get("type") or ""),
                "scheme": str(resolved.get("scheme") or ""),
                "name": str(resolved.get("name") or ""),
                "in": str(resolved.get("in") or ""),
                "bearerFormat": str(resolved.get("bearerFormat") or ""),
            }

    operations: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    paths = document.get("paths") if isinstance(document.get("paths"), dict) else {}
    for path in sorted(paths):
        path_item = paths.get(path) or {}
        resolved_item = _resolve_ref(document, path_item)
        if not isinstance(resolved_item, dict):
            continue
        path_params = [
            _resolve_ref(document, p) for p in (resolved_item.get("parameters") or []) if isinstance(p, (dict,))
        ]
        for method in HTTP_METHODS:
            operation = resolved_item.get(method)
            if not isinstance(operation, dict):
                continue
            operation_id = str(operation.get("operationId") or "").strip() or f"{method}_{_slug(path)}"
            base_id = operation_id
            suffix = 2
            while operation_id in used_ids:
                operation_id = f"{base_id}_{suffix}"
                suffix += 1
            used_ids.add(operation_id)

            merged: dict[tuple[str, str], dict[str, Any]] = {}
            for param in [*path_params, *[_resolve_ref(document, p) for p in (operation.get("parameters") or [])]]:
                if not isinstance(param, dict) or not param.get("name"):
                    continue
                merged[(str(param["name"]), str(param.get("in") or "query"))] = param
            parameters = [
                {
                    "name": str(param["name"]),
                    "in": str(param.get("in") or "query"),
                    "required": bool(param.get("required")),
                    "description": str(param.get("description") or ""),
                    "schema": _schema_summary(document, param.get("schema") or {}),
                }
                for param in merged.values()
            ]

            request_body: dict[str, Any] = {"required": False, "content": {}}
            raw_body = _resolve_ref(document, operation.get("requestBody")) if operation.get("requestBody") else None
            if isinstance(raw_body, dict):
                request_body["required"] = bool(raw_body.get("required"))
                for mime, media in (raw_body.get("content") or {}).items():
                    schema = (media or {}).get("schema") if isinstance(media, dict) else None
                    request_body["content"][str(mime)] = {"schema": _schema_summary(document, schema)}

            responses: dict[str, Any] = {}
            for code, response in (operation.get("responses") or {}).items():
                resolved_response = _resolve_ref(document, response)
                if isinstance(resolved_response, dict):
                    content = resolved_response.get("content") or {}
                    first_schema = None
                    if isinstance(content, dict) and content:
                        first_media = next(iter(content.values()))
                        first_schema = (first_media or {}).get("schema") if isinstance(first_media, dict) else None
                    responses[str(code)] = {
                        "description": str(resolved_response.get("description") or ""),
                        "schema": _schema_summary(document, first_schema),
                    }

            operations.append(
                {
                    "operation_id": operation_id,
                    "method": method.upper(),
                    "path": path,
                    "summary": str(operation.get("summary") or operation.get("description") or "")[:300],
                    "parameters": parameters,
                    "request_body": request_body,
                    "responses": responses,
                }
            )

    return {
        "title": str(info.get("title") or "Untitled API"),
        "version": str(info.get("version") or ""),
        "description": str(info.get("description") or "")[:1000],
        "servers": servers,
        "security": {"schemes": schemes, "required": bool(document.get("security"))},
        "operations": operations,
    }


def default_params_for(operation: dict[str, Any]) -> dict[str, Any]:
    """Schema default/example values for an operation's parameters (validation aid)."""
    filled: dict[str, Any] = {}
    for param in operation.get("parameters") or []:
        schema = param.get("schema") or {}
        if "default" in schema:
            filled[str(param["name"])] = schema["default"]
        elif "example" in schema:
            filled[str(param["name"])] = schema["example"]
    return filled


def pick_validation_operation(operations: list[dict[str, Any]]) -> dict[str, Any] | None:
    """Prefer a GET with the fewest required parameters (safest probe)."""
    gets = [op for op in operations if str(op.get("method", "")).upper() == "GET"]
    pool = gets or operations
    if not pool:
        return None

    def required_count(op: dict[str, Any]) -> int:
        return sum(1 for p in op.get("parameters") or [] if p.get("required"))

    return sorted(pool, key=lambda op: (required_count(op), str(op.get("path", ""))))[0]


# ------------------------------------------------------------------ execute


def _apply_auth(headers: dict[str, str], query: list[tuple[str, Any]], security: dict[str, Any], api_key: str) -> None:
    schemes = security.get("schemes") or {}
    for scheme in schemes.values():
        if not isinstance(scheme, dict):
            continue
        scheme_type = str(scheme.get("type") or "").lower()
        if scheme_type == "apikey":
            location = str(scheme.get("in") or "header").lower()
            header_name = str(scheme.get("name") or "X-API-Key")
            if location == "query":
                query.append((header_name, api_key))
            elif location == "cookie":
                headers["Cookie"] = f"{header_name}={api_key}"
            else:
                headers[header_name] = api_key
            return
        if scheme_type == "http":
            http_scheme = str(scheme.get("scheme") or "bearer").lower()
            if http_scheme == "basic":
                import base64

                headers["Authorization"] = "Basic " + base64.b64encode(api_key.encode()).decode()
            else:
                headers["Authorization"] = f"Bearer {api_key}"
            return


async def execute_operation(
    *,
    spec: dict[str, Any],
    operation: dict[str, Any],
    params: dict[str, Any],
    api_key: str | None,
    client: Any,
) -> dict[str, Any]:
    """Execute one parsed operation against its first server.

    ``client`` is an httpx.AsyncClient (guarded in production, mock in tests).
    Returns {status_code, ok, data}; raises OpenApiError on transport failure
    or unfulfillable requests (missing required path params / credential).
    """
    remaining = {str(k): v for k, v in (params or {}).items() if not str(k).startswith("_")}
    servers = spec.get("servers") or []
    if not servers:
        raise OpenApiError("The specification declares no server URL to call.")
    server_url = str(servers[0].get("url") or "").rstrip("/")
    for var_match in re.findall(r"\{(\w+)\}", server_url):
        entry = ((servers[0].get("variables") or {}).get(var_match) or {})
        server_url = server_url.replace("{" + var_match + "}", str(entry.get("default") or ""), 1)

    path = str(operation.get("path") or "")
    for placeholder in re.findall(r"\{([^}/]+)\}", path):
        if placeholder not in remaining or remaining.get(placeholder) in (None, ""):
            raise OpenApiError(f"Missing required path parameter {placeholder!r} for {operation.get('operation_id')}.")
        path = path.replace("{" + placeholder + "}", quote(str(remaining.pop(placeholder)), safe=""), 1)
    url = server_url + path

    body = remaining.pop("body", None)
    query_pairs: list[tuple[str, Any]] = []
    for key, value in remaining.items():
        if value is None:
            continue
        if isinstance(value, (list, tuple)):
            query_pairs.extend((key, item) for item in value)
        elif isinstance(value, (dict,)):
            continue  # nested objects are not query parameters; pass via body explicitly
        else:
            query_pairs.append((key, value))

    security = spec.get("security") or {}
    headers = {"Accept": "application/json"}
    if security.get("schemes"):
        if api_key:
            _apply_auth(headers, query_pairs, security, api_key)
        elif security.get("required"):
            raise OpenApiError("This API requires a credential; configure one before executing.")

    method = str(operation.get("method") or "GET").upper()
    try:
        response = await client.request(
            method,
            url,
            params=query_pairs or None,
            json=body if body is not None else None,
            headers=headers,
        )
    except Exception as exc:  # noqa: BLE001 - transport failures are explicit errors
        raise OpenApiError(f"{method} {url} failed: {exc}") from exc

    text = response.text or ""
    data: Any
    try:
        data = response.json()
    except ValueError:
        data = {"text": text[:8000]}
    return {
        "status_code": int(response.status_code),
        "ok": 200 <= int(response.status_code) < 300,
        "data": data,
    }
