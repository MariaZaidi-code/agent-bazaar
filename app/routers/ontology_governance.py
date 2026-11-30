"""Phase 11 + Stage C — read-only ontology provenance + version + impact API.

No KG writes, no secrets, no admin. Reads the shared `OntologyGovernanceStore`
(app.state.ontology_governance / app.state.services.ontology_governance) and,
for impact, the authoritative `KgStore`. Approved KG remains readable.
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request

from agent_bazaar.kg.impact import OntologyImpactAnalyzer
from app.integration.nvidia_provenance_view import proposal_view


def _governance(request: Request):  # noqa: ANN202
    app = request.app
    gov = getattr(app.state, "ontology_governance", None)
    if gov is None:
        services = getattr(app.state, "services", None)
        gov = getattr(services, "ontology_governance", None) if services is not None else None
    return gov


def _kg_store(request: Request):  # noqa: ANN202
    services = getattr(request.app.state, "services", None)
    knowledge = getattr(services, "knowledge", None) if services is not None else None
    return getattr(knowledge, "store", None) if knowledge is not None else None


def register_ontology_routes(app: FastAPI) -> None:
    @app.get("/api/ontology/proposals")
    async def list_proposals(request: Request) -> dict[str, Any]:
        store = _governance(request)
        items = [proposal_view(p) for p in store.list_proposals()] if store is not None else []
        return {"proposals": items, "count": len(items), "read_only": True}

    @app.get("/api/ontology/version")
    async def ontology_versions(request: Request) -> dict[str, Any]:
        store = _governance(request)
        versions = [v.model_dump(mode="json") for v in store.versions()] if store is not None else []
        return {"versions": versions, "count": len(versions), "read_only": True}

    @app.get("/api/ontology/impact")
    async def ontology_impact(request: Request, subject: str) -> dict[str, Any]:
        kg = _kg_store(request)
        tools = kg.list_tools() if kg is not None and hasattr(kg, "list_tools") else []
        mappings: list[dict[str, Any]] = []
        report = OntologyImpactAnalyzer().analyze(subject, tools=list(tools), mappings=mappings)
        return {"impact": report.model_dump(mode="json"), "read_only": True}
