"""Deterministic natural-language discovery for published agents.

Ranking contract is taken from the documented formula in
``luthersystems/agentsearch`` (MIT), *implemented independently here* because
that repository ships only a specification, no code:

    final_score = query_fit x overall

* ``query_fit``    — token overlap between the query and real stored fields
  (name, summary, category, capability ids, allowed-service names/capability).
* ``overall``      — mean measured trust score of the agent's allowed
  providers, with honestly-labelled neutrality when nothing has been
  measured.  Nothing is invented; agents with no recorded evidence are not
  given inflated scores.
* Results always carry which terms matched in which fields ("match evidence")
  and which areas contributed ("reasoning").

This is a *ranking* layer only; it neither fabricates agents nor bypasses
authorization or ontology governance.
"""

from __future__ import annotations

import re
from typing import Any

TOKEN_RE = re.compile(r"[a-z0-9]+")

STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "for", "get", "give", "i", "in", "is", "it", "me",
        "my", "of", "on", "or", "please", "the", "to", "want", "what", "with", "you",
    }
)


def _tokens(text: str) -> list[str]:
    return [token for token in TOKEN_RE.findall(text.lower()) if token not in STOPWORDS and len(token) > 1]


def _unique(tokens: list[str]) -> list[str]:
    seen: list[str] = []
    for token in tokens:
        if token not in seen:
            seen.append(token)
    return seen


def score_query_fit(
    query: str,
    *,
    name: str = "",
    summary: str = "",
    category: str = "",
    capabilities: list[str] | None = None,
    service_texts: list[str] | None = None,
) -> dict[str, Any]:
    """Fraction of query tokens that occur in real fields, weighted by field.

    Field weights are structural, not learned: a hit in the name counts
    fully, a hit in the summary counts slightly less, hits in capability or
    service descriptors count for discovery but are not inflated.
    """
    query_tokens = _unique(_tokens(query))
    if not query_tokens:
        return {"query_fit": 0.0, "matched_fields": {}, "matched_terms": [], "query_terms": []}

    fields = {
        "name": (name or "").lower(),
        "summary": (summary or "").lower(),
        "category": (category or "").lower(),
        "capabilities": " ".join(capabilities or []).lower(),
        "services": " ".join(service_texts or []).lower(),
    }
    weights = {"name": 1.0, "summary": 0.9, "category": 0.7, "capabilities": 0.8, "services": 0.8}

    matched_fields: dict[str, list[str]] = {}
    best_per_token: dict[str, float] = {}
    for token in query_tokens:
        best_per_token[token] = 0.0
        for field, text in fields.items():
            if re.search(rf"\b{re.escape(token)}\b", text) or token in text:
                matched_fields.setdefault(field, [])
                if token not in matched_fields[field]:
                    matched_fields[field].append(token)
                best_per_token[token] = max(best_per_token[token], weights[field])

    total_weight = sum(best_per_token.values())
    query_fit = round(min(1.0, total_weight / len(query_tokens)), 6)
    return {
        "query_fit": query_fit,
        "matched_fields": matched_fields,
        "matched_terms": [token for token in query_tokens if best_per_token[token] > 0],
        "query_terms": query_tokens,
    }


def score_overall(trust_rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregate measured trust; honestly mark when nothing was measured."""
    if not trust_rows:
        return {"overall_score": 0.5, "evidence": 0, "evidence_level": "none", "contradictions": 0, "demoted": False}

    def num(row: dict[str, Any], key: str) -> float:
        value = row.get(key, 0) or 0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0.0

    scores = [min(1.0, max(0.0, num(row, "score"))) for row in trust_rows]
    observations = sum(
        int(num(row, "calls")) + int(num(row, "probes")) + int(num(row, "schema_pass")) for row in trust_rows
    )
    contradictions = sum(int(num(row, "contradictions")) for row in trust_rows)
    demoted = any(bool(row.get("demoted")) for row in trust_rows)
    rated = sum(int(num(row, "ratings_count")) for row in trust_rows)

    overall = round(sum(scores) / len(scores), 6)
    if observations == 0 and rated == 0:
        evidence_level = "none"
    elif observations + rated < 5:
        evidence_level = "limited"
    else:
        evidence_level = "measured"
    return {
        "overall_score": overall,
        "evidence": observations + rated,
        "evidence_level": evidence_level,
        "contradictions": contradictions,
        "demoted": demoted,
    }


def rank_agents(
    query: str,
    agents: list[dict[str, Any]],
    *,
    trust_for: Any,
    tool_for: Any,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Rank agents; ``trust_for(provider_id, capability)`` and
    ``tool_for(tool_id)`` read real stored data; nothing is invented."""
    results: list[dict[str, Any]] = []
    for agent in agents:
        capabilities = [str(item) for item in (agent.get("capabilities") or []) if isinstance(item, str)]
        services: list[str] = []
        trust_rows: list[dict[str, Any]] = []
        dependencies: list[dict[str, str]] = []
        for tool_id in capabilities:
            tool = tool_for(tool_id)
            if not tool:
                dependencies.append({"tool_id": tool_id, "name": tool_id, "status": "unavailable"})
                continue
            provider_id = str(tool.get("provider_id") or "")
            services.append(
                " ".join(
                    filter(
                        None,
                        [
                            str(tool.get("name") or ""),
                            str(tool.get("description") or ""),
                            str(tool.get("capability") or ""),
                            tool_id,
                        ],
                    )
                )
            )
            dependencies.append(
                {
                    "tool_id": tool_id,
                    "name": str(tool.get("name") or tool_id),
                    "provider_id": provider_id,
                    "status": "available",
                }
            )
            trust_rows.append(trust_for(provider_id, str(tool.get("capability") or "")))

        fit = score_query_fit(
            query,
            name=str(agent.get("name") or ""),
            summary=str(agent.get("summary") or ""),
            category=str(agent.get("category") or ""),
            capabilities=capabilities,
            service_texts=services,
        )
        overall = score_overall(trust_rows)
        final_score = round(fit["query_fit"] * overall["overall_score"], 6)

        reasoning: list[str] = []
        if fit["matched_terms"]:
            hits = ", ".join(fit["matched_terms"][:8])
            reasoning.append(f"query terms matched: {hits}")
            for field, terms in sorted(fit["matched_fields"].items()):
                reasoning.append(f"{field} match: {', '.join(terms[:6])}")
        else:
            reasoning.append("no query term matched name, summary, category or services")
        if overall["evidence_level"] == "none":
            reasoning.append("no recorded calls/probes for its services; trust shown as neutral, not measured")
        else:
            reasoning.append(
                f"trust from {overall['evidence']} recorded observation(s); mean score {overall['overall_score']}"
            )
        if overall["contradictions"]:
            reasoning.append(f"{overall['contradictions']} contradiction(s) recorded")
        if overall["demoted"]:
            reasoning.append("a provider it uses is currently demoted")
        missing = [item["tool_id"] for item in dependencies if item.get("status") == "unavailable"]
        if missing:
            reasoning.append(f"requires unavailable capability ids: {', '.join(missing[:5])}")

        results.append(
            {
                **{key: agent.get(key) for key in (
                    "agent_id", "name", "summary", "category", "version", "version_status",
                    "version_id", "created_at", "updated_at", "visibility",
                )},
                "query_fit": fit["query_fit"],
                "overall_score": overall["overall_score"],
                "final_score": final_score,
                "evidence_level": overall["evidence_level"],
                "evidence": overall["evidence"],
                "match_evidence": {
                    "matched_terms": fit["matched_terms"],
                    "matched_fields": fit["matched_fields"],
                    "query_terms": fit["query_terms"],
                },
                "reasoning": reasoning,
                "dependencies": dependencies,
                "capabilities": capabilities,
            }
        )

    results.sort(key=lambda row: (-row["final_score"], -row["query_fit"], str(row.get("name") or "")))
    return results[: max(1, min(50, int(limit)))]
