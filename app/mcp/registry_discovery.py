"""Official MCP Registry discovery (integration E).

Thin adapter over the public registry REST API (``registry.modelcontextprotocol.io``,
v0.1 frozen API): ``GET /v0.1/servers?search=…&version=latest``. Discovery
only — the registry is a directory of MCP servers, not an installer; found
servers appear in the Tool Catalog with their published package/transport
metadata, and connecting one remains the MCP manager's job. Fetches go through
the same SSRF-guarded client as external-agent verification.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import quote

from app.agents.external_registry import guarded_http_client

__all__ = ["MCP_REGISTRY_BASE", "McpRegistryError", "search_mcp_registry"]

MCP_REGISTRY_BASE = "https://registry.modelcontextprotocol.io/v0.1"


class McpRegistryError(ValueError):
    """Registry discovery failure (surfaced honestly, never as empty success)."""


def _normalize_server(entry: Any) -> dict[str, Any] | None:
    if not isinstance(entry, dict):
        return None
    server = entry.get("server")
    if not isinstance(server, dict) or not server.get("name"):
        return None
    transports: list[str] = []
    packages: list[dict[str, Any]] = []
    for package in server.get("packages") or []:
        if not isinstance(package, dict):
            continue
        transport = package.get("transport")
        transport_type = str(transport.get("type") or "") if isinstance(transport, dict) else ""
        if transport_type and transport_type not in transports:
            transports.append(transport_type)
        packages.append(
            {
                "registry_type": str(package.get("registryType") or ""),
                "identifier": str(package.get("identifier") or ""),
                "transport": transport_type,
            }
        )
    repository = server.get("repository") if isinstance(server.get("repository"), dict) else {}
    return {
        "name": str(server.get("name") or ""),
        "title": str(server.get("title") or server.get("name") or ""),
        "description": str(server.get("description") or "")[:400],
        "version": str(server.get("version") or ""),
        "transports": transports,
        "packages": packages,
        "repository_url": str(repository.get("url") or ""),
    }


def search_mcp_registry(
    query: str,
    limit: int = 12,
    *,
    client_factory: Any = None,
) -> list[dict[str, Any]]:
    """Search the official MCP Registry (latest versions). Synchronous fetch;
    callers should dispatch via a threadpool."""
    limit = max(1, min(50, limit))
    params = [f"version=latest", f"limit={limit}"]
    needle = (query or "").strip()
    if needle:
        params.append(f"search={quote(needle, safe='')}")
    url = f"{MCP_REGISTRY_BASE}/servers?" + "&".join(params)

    factory = client_factory or (lambda timeout: guarded_http_client(timeout))
    client = factory(20.0)
    owns = client_factory is None
    try:
        try:
            response = client.get(url, headers={"Accept": "application/json"})
        except Exception as exc:  # noqa: BLE001
            raise McpRegistryError(f"MCP Registry request failed: {exc}") from exc
        if getattr(response, "status_code", 0) != 200:
            raise McpRegistryError(f"MCP Registry returned HTTP {getattr(response, 'status_code', '?')}.")
        try:
            data = response.json()
        except ValueError as exc:
            raise McpRegistryError("MCP Registry response was not valid JSON.") from exc
    finally:
        if owns:
            client.close()

    if not isinstance(data, dict):
        raise McpRegistryError("MCP Registry response was not a JSON object.")
    results = []
    for entry in data.get("servers") or []:
        normalized = _normalize_server(entry)
        if normalized is not None:
            results.append(normalized)
    return results
