"""Agent Marketplace aggregation layer.

Reuses the existing architecture only: published agent definitions from
``PlatformStore`` (``list_agents``/``agent``), tool metadata from the
knowledge graph, measured trust from ``TrustRegistry``, the documented
``rank_agents`` discovery formula, the GraphRAG retriever (ontology synonym
expansion included) and the ``CapabilityMarketplace`` provider matcher.

Nothing here invents catalogue entries, ratings or match scores: every field
is derived from stored agent definitions, capability metadata or measured
trust rows. Agents with no recorded evidence say so honestly
(``evidence_level="none"``, ``overall_score=None`` in summaries).
"""

from __future__ import annotations

import re
from typing import Any

from app.agents.agent_discovery import rank_agents, score_overall


def _tool_dict(tool: Any) -> dict[str, Any]:
    try:
        return tool.model_dump(mode="json")
    except AttributeError:  # pragma: no cover - non-pydantic graphs in tests
        return dict(tool)


def _trust_for(state: Any, provider_id: str, capability: str = "") -> dict[str, Any]:
    try:
        return state.trust.get(provider_id, capability or None)
    except TypeError:  # pragma: no cover - legacy trust doubles
        return state.trust.get(provider_id)


def _installations_by_agent(state: Any, user_id: str, workspace_id: str, authenticated: bool) -> dict[str, dict[str, Any]]:
    if not authenticated:
        return {}
    try:
        rows = state.platform.installations(user_id, workspace_id)
    except Exception:  # pragma: no cover - defensive; listing must not fail on installs
        return {}
    return {str(row.get("agent_id")): row for row in rows if row.get("agent_id")}


def enrich_agent(state: Any, agent: dict[str, Any], installations: dict[str, Any] | None = None) -> dict[str, Any]:
    """Attach dependencies, providers, trust summary and install status."""
    item = dict(agent)
    item.pop("owner_user_id", None)
    item.pop("workspace_id", None)
    capabilities = [str(c) for c in (item.get("capabilities") or []) if isinstance(c, str)]

    dependencies: list[dict[str, Any]] = []
    trust_rows: list[dict[str, Any]] = []
    providers: list[str] = []
    for tool_id in capabilities:
        tool_obj = state.graph.get(tool_id) if getattr(state, "graph", None) is not None else None
        if tool_obj is None:
            dependencies.append(
                {
                    "tool_id": tool_id,
                    "name": tool_id,
                    "capability": "",
                    "provider_id": "",
                    "description": "",
                    "status": "unavailable",
                    "execution": "",
                    "is_executable": False,
                    "inputs": [],
                    "outputs": [],
                    "trust": None,
                }
            )
            continue
        tool = _tool_dict(tool_obj)
        provider_id = str(tool.get("provider_id") or "")
        capability = str(tool.get("capability") or "")
        if provider_id and provider_id not in providers:
            providers.append(provider_id)
        trust_row = _trust_for(state, provider_id, capability) if provider_id else {}
        if trust_row:
            trust_rows.append(trust_row)
        dependencies.append(
            {
                "tool_id": tool_id,
                "name": str(tool.get("name") or tool_id),
                "capability": capability,
                "provider_id": provider_id,
                "description": str(tool.get("description") or ""),
                "status": "available",
                "execution": str(tool.get("execution") or ""),
                "is_executable": bool(tool.get("is_executable")),
                "inputs": [str(i.get("concept") or i.get("name") or "") for i in (tool.get("inputs") or []) if isinstance(i, dict)],
                "outputs": [str(o.get("concept") or o.get("name") or "") for o in (tool.get("outputs") or []) if isinstance(o, dict)],
                "trust": (
                    trust_row.get("score")
                    if trust_row
                    and (
                        float(trust_row.get("evidence") or 0)
                        + float(trust_row.get("calls") or 0)
                        + float(trust_row.get("probes") or 0)
                        + float(trust_row.get("schema_pass") or 0)
                        + float(trust_row.get("ratings_count") or 0)
                    )
                    > 0
                    else None
                ),
                "trust_evidence": trust_row.get("evidence") if trust_row else None,
                "demoted": bool(trust_row.get("demoted")) if trust_row else False,
            }
        )

    if trust_rows:
        summary = score_overall(trust_rows)
        if not summary.get("evidence"):
            # Registry defaults (score 0.5, zero observations) are not a
            # measurement; display summaries must not present them as one.
            summary = {**summary, "overall_score": None}
    else:
        summary = {
            "overall_score": None,
            "evidence": 0,
            "evidence_level": "none",
            "contradictions": 0,
            "demoted": False,
        }

    installation = (installations or {}).get(str(item.get("agent_id")))
    if installation:
        install_status = {
            "installed": True,
            "enabled": bool(installation.get("enabled")),
            "installation_id": installation.get("installation_id"),
            "installed_at": installation.get("created_at"),
            "label": "Installed" if installation.get("enabled") else "Installed (disabled)",
        }
    else:
        install_status = {
            "installed": False,
            "enabled": False,
            "installation_id": None,
            "installed_at": None,
            "label": "Not installed",
        }

    item["dependencies"] = dependencies
    item["providers"] = providers
    item["provider_dependencies"] = providers
    item["missing_dependencies"] = [d["tool_id"] for d in dependencies if d["status"] == "unavailable"]
    item["trust_summary"] = summary
    # Flat convenience fields for listing/search UIs (same measured values).
    item["evidence_level"] = summary["evidence_level"]
    item["evidence_count"] = summary["evidence"]
    item["install_status"] = install_status
    item["installed"] = install_status["installed"]
    item["installation_id"] = install_status["installation_id"]
    item["is_own"] = bool(installation and installation.get("installed_by"))
    return item


def _published_agents(state: Any, user_id: str, workspace_id: str, authenticated: bool) -> list[dict[str, Any]]:
    agents = (
        state.platform.list_agents(user_id, workspace_id)
        if authenticated
        else state.platform.list_agents(public_only=True)
    )
    return [a for a in agents if a.get("version_status") == "published"]


def _matches_query(agent: dict[str, Any], query: str) -> bool:
    if not query:
        return True
    haystacks = [
        str(agent.get("name") or ""),
        str(agent.get("summary") or ""),
        str(agent.get("category") or ""),
        " ".join(agent.get("capabilities") or []),
        " ".join(str(d.get("name") or "") + " " + str(d.get("capability") or "") + " " + str(d.get("provider_id") or "") for d in agent.get("dependencies") or []),
    ]
    return any(query in h.casefold() for h in haystacks)


def list_marketplace(
    state: Any,
    *,
    user_id: str,
    workspace_id: str,
    authenticated: bool,
    q: str = "",
    category: str = "",
    capability: str = "",
    provider: str = "",
    installed_only: bool = False,
    min_trust: float = 0.0,
    evidence_level: str = "",
    sort: str = "updated",
    page: int = 1,
    page_size: int = 12,
) -> dict[str, Any]:
    installations = _installations_by_agent(state, user_id, workspace_id, authenticated)
    published = _published_agents(state, user_id, workspace_id, authenticated)
    enriched = [enrich_agent(state, a, installations) for a in published]

    # Facets describe the real catalogue (before per-filter narrowing).
    categories: dict[str, int] = {}
    capability_ids: dict[str, int] = {}
    provider_ids: dict[str, int] = {}
    for agent in enriched:
        cat = str(agent.get("category") or "custom")
        categories[cat] = categories.get(cat, 0) + 1
        for cap in agent.get("capabilities") or []:
            capability_ids[cap] = capability_ids.get(cap, 0) + 1
        for prov in agent.get("providers") or []:
            provider_ids[prov] = provider_ids.get(prov, 0) + 1

    query = q.strip().casefold()
    filtered = enriched
    if query:
        filtered = [a for a in filtered if _matches_query(a, query)]
    if category.strip():
        wanted = category.strip().casefold()
        filtered = [a for a in filtered if str(a.get("category") or "").casefold() == wanted]
    if capability.strip():
        wanted_cap = capability.strip().casefold()
        filtered = [
            a for a in filtered
            if wanted_cap in [c.casefold() for c in (a.get("capabilities") or [])]
            or wanted_cap in [str(d.get("capability") or "").casefold() for d in (a.get("dependencies") or [])]
            or wanted_cap in [str(d.get("tool_id") or "").casefold() for d in (a.get("dependencies") or [])]
        ]
    if provider.strip():
        wanted_prov = provider.strip().casefold()
        filtered = [a for a in filtered if wanted_prov in [p.casefold() for p in (a.get("providers") or [])]]
    if installed_only:
        filtered = [a for a in filtered if a["install_status"]["installed"]]
    if evidence_level.strip():
        wanted_level = evidence_level.strip().casefold()
        filtered = [a for a in filtered if str(a.get("evidence_level") or "").casefold() == wanted_level]
    if min_trust > 0:
        filtered = [
            a for a in filtered
            if a.get("trust_summary", {}).get("overall_score") is not None
            and float(a["trust_summary"]["overall_score"]) >= min_trust
        ]

    if sort == "name":
        filtered.sort(key=lambda a: str(a.get("name") or "").casefold())
    elif sort == "trust":
        filtered.sort(key=lambda a: (-(float(a["trust_summary"]["overall_score"]) if a["trust_summary"].get("overall_score") is not None else -1.0), str(a.get("name") or "").casefold()))
    elif sort == "evidence":
        filtered.sort(key=lambda a: (-int(a.get("evidence_count") or 0), str(a.get("name") or "").casefold()))
    elif sort == "capabilities":
        filtered.sort(key=lambda a: (-len(a.get("capabilities") or []), str(a.get("name") or "").casefold()))
    else:  # updated (default; platform already orders newest-first)
        filtered.sort(key=lambda a: str(a.get("updated_at") or ""), reverse=True)

    total = len(filtered)
    page_size = max(1, min(100, int(page_size)))
    page = max(1, int(page))
    pages = max(1, (total + page_size - 1) // page_size) if total else 1
    start = (page - 1) * page_size
    page_items = filtered[start : start + page_size]
    return {
        "agents": page_items,
        "total": total,
        "count": len(page_items),
        "page": page,
        "page_size": page_size,
        "pages": pages,
        "categories": [{"name": k, "count": v} for k, v in sorted(categories.items(), key=lambda kv: (-kv[1], kv[0]))],
        "capabilities": [{"id": k, "count": v} for k, v in sorted(capability_ids.items(), key=lambda kv: (-kv[1], kv[0]))],
        "providers": [{"id": k, "count": v} for k, v in sorted(provider_ids.items(), key=lambda kv: (-kv[1], kv[0]))],
        "authenticated": authenticated,
    }


def agent_detail(state: Any, agent: dict[str, Any], installations: dict[str, Any] | None = None) -> dict[str, Any]:
    enriched = enrich_agent(state, agent, installations)
    operations = [
        {
            "tool_id": d["tool_id"],
            "name": d["name"],
            "capability": d["capability"],
            "provider_id": d["provider_id"],
            "description": d["description"],
            "inputs": d["inputs"],
            "outputs": d["outputs"],
            "execution": d["execution"],
            "is_executable": d["is_executable"],
            "status": d["status"],
        }
        for d in enriched["dependencies"]
    ]
    limitations: list[str] = []
    if enriched["missing_dependencies"]:
        limitations.append(
            "Required capabilities are not in the current catalogue: " + ", ".join(enriched["missing_dependencies"])
        )
    if enriched["trust_summary"]["evidence_level"] == "none":
        limitations.append("This agent has not been evaluated yet: no recorded calls, probes or ratings for its providers.")
    if enriched["trust_summary"].get("demoted"):
        limitations.append("A provider this agent uses is currently demoted.")
    if not enriched["capabilities"]:
        limitations.append("No capabilities declared; execution depends only on its instructions and approved tools at run time.")

    enriched["supported_operations"] = operations
    enriched["input_schema"] = agent.get("input_schema") or {}
    enriched["output_schema"] = agent.get("output_schema") or {}
    enriched["permissions"] = agent.get("permissions") or {}
    enriched["limitations"] = limitations
    # Examples are real operations verbatim from capability metadata.
    enriched["examples"] = [
        {
            "title": op["name"],
            "capability": op["capability"],
            "provider_id": op["provider_id"],
            "description": op["description"],
            "inputs": op["inputs"],
            "outputs": op["outputs"],
        }
        for op in operations
        if op["status"] == "available"
    ]
    enriched["compatibility"] = {
        "suitable_for": str(agent.get("summary") or ""),
        "capabilities": enriched["capabilities"],
        "missing_dependencies": enriched["missing_dependencies"],
        "providers": enriched["providers"],
        "input_schema": enriched["input_schema"],
        "output_schema": enriched["output_schema"],
        "available": agent.get("version_status") == "published",
    }
    return enriched


def compare_agents(detailed: list[dict[str, Any]]) -> dict[str, Any]:
    def value(agent: dict[str, Any], field: str) -> Any:
        if field == "capabilities":
            return list(agent.get("capabilities") or [])
        if field == "providers":
            return list(agent.get("providers") or [])
        if field == "trust":
            summary = agent.get("trust_summary") or {}
            return {"overall_score": summary.get("overall_score"), "evidence_level": summary.get("evidence_level"), "evidence": summary.get("evidence")}
        if field == "installation":
            return (agent.get("install_status") or {}).get("label")
        if field == "dependencies":
            return [d.get("tool_id") for d in agent.get("dependencies") or []]
        if field == "input_schema":
            return "declared" if agent.get("input_schema") else "not declared"
        if field == "output_schema":
            return "declared" if agent.get("output_schema") else "not declared"
        return agent.get(field)

    fields = [
        ("category", "Category"),
        ("version", "Version"),
        ("visibility", "Visibility"),
        ("capabilities", "Capabilities"),
        ("providers", "Provider dependencies"),
        ("dependencies", "Tools"),
        ("trust", "Trust evidence"),
        ("installation", "Installation"),
        ("input_schema", "Input schema"),
        ("output_schema", "Output schema"),
    ]
    rows = []
    for field, label in fields:
        values = {str(a.get("agent_id")): value(a, field) for a in detailed}
        distinct = {str(v) for v in values.values()}
        rows.append({"field": field, "label": label, "values": values, "differs": len(distinct) > 1})
    return {
        "agents": detailed,
        "count": len(detailed),
        "comparison": rows,
    }


def discover(
    state: Any,
    *,
    user_id: str,
    workspace_id: str,
    authenticated: bool,
    query: str,
    limit: int = 10,
) -> dict[str, Any]:
    """Natural-language task -> agents, via the existing rank_agents formula,
    GraphRAG retriever (with governed ontology synonyms) and, when a single
    capability resolves, the CapabilityMarketplace provider matcher."""
    published = _published_agents(state, user_id, workspace_id, authenticated)
    tools = {tool.id: tool for tool in state.graph.all()} if getattr(state, "graph", None) is not None else {}

    def tool_for(tool_id: str) -> dict[str, Any] | None:
        tool = tools.get(tool_id)
        return _tool_dict(tool) if tool is not None else None

    def trust_for(provider_id: str, capability: str = "") -> dict[str, Any]:
        return _trust_for(state, provider_id, capability)

    ranked = rank_agents(query, published, trust_for=trust_for, tool_for=tool_for, limit=limit)
    installations = _installations_by_agent(state, user_id, workspace_id, authenticated)

    # Ontology/retriever evidence: relevant capability concepts for this task.
    concepts: list[dict[str, Any]] = []
    retriever = getattr(state, "retriever", None)
    if retriever is not None and query.strip():
        try:
            # Discovery evidence must be earned: exclude standby mirrors and
            # hits with no lexical evidence, and look past the first page so
            # genuinely matching tools are not crowded out by weak ties.
            for tool, score, reasons in retriever.search(query.strip(), top_k=12):
                if str(tool.id).endswith("-backup"):
                    continue
                lexical_ok = False
                for reason in reasons or []:
                    m = re.search(r"lexical similarity ([0-9]*\.?[0-9]+)", str(reason))
                    if m and float(m.group(1)) > 0:
                        lexical_ok = True
                        break
                if not lexical_ok:
                    continue
                concepts.append(
                    {
                        "tool_id": tool.id,
                        "name": tool.name,
                        "capability": tool.capability,
                        "provider_id": tool.provider_id,
                        "score": round(float(score), 4) if score is not None else None,
                        "reasons": list(reasons or []),
                    }
                )
                if len(concepts) >= 5:
                    break
        except Exception:  # pragma: no cover - retriever is best-effort evidence
            concepts = []

    agents: list[dict[str, Any]] = []
    for row in ranked:
        matched_terms = list((row.get("match_evidence") or {}).get("matched_terms") or [])
        query_terms = list((row.get("match_evidence") or {}).get("query_terms") or [])
        missing_terms = [t for t in query_terms if t not in matched_terms]
        matched_capabilities = [
            cap for cap in (row.get("capabilities") or [])
            if any(term in cap.casefold() or cap.casefold() in term for term in matched_terms)
        ]
        enriched = enrich_agent(state, {**row, "capabilities": row.get("capabilities") or []}, installations)
        # rank_agents returns a slim projection; restore full stored fields.
        full = next((a for a in published if a.get("agent_id") == row.get("agent_id")), {})
        enriched.update(
            {
                "summary": full.get("summary") or row.get("summary") or "",
                "category": full.get("category") or row.get("category") or "",
                "instructions": full.get("instructions") or "",
                "input_schema": full.get("input_schema") or {},
                "output_schema": full.get("output_schema") or {},
            }
        )
        enriched.update(
            {
                "query_fit": row.get("query_fit"),
                "overall_score": row.get("overall_score"),
                "final_score": row.get("final_score"),
                "match_evidence": row.get("match_evidence"),
                "reasoning": row.get("reasoning") or [],
                "matched_terms": matched_terms,
                "missing_terms": missing_terms,
                "matched_capabilities": matched_capabilities,
                "missing_capabilities": missing_terms,
            }
        )
        agents.append(enriched)

    # Provider-level matches for the top resolved capability, when available.
    provider_matches: list[dict[str, Any]] = []
    market = getattr(state, "marketplace", None)
    if market is not None and concepts:
        resolved = str(concepts[0].get("capability") or "")
        if resolved:
            try:
                provider_matches = [
                    {
                        "provider": m.listing.provider,
                        "capability": m.listing.capability,
                        "trust": m.listing.trust,
                        "score": m.score,
                        "reasons": m.reasons,
                        "evidence": m.listing.evidence,
                    }
                    for m in market.match(resolved)[:10]
                ]
            except Exception:  # pragma: no cover
                provider_matches = []

    query_terms_all: list[str] = []
    for row in ranked:
        for term in (row.get("match_evidence") or {}).get("query_terms") or []:
            if term not in query_terms_all:
                query_terms_all.append(term)

    return {
        "query": query,
        "interpreted_terms": query_terms_all,
        "concepts": concepts,
        "agents": agents,
        "count": len(agents),
        "provider_matches": provider_matches,
    }
