"""App-layer NVIDIA-only ontology generation for `agent_bazaar`.

Bridges the read-only NVIDIA adapter (`nvidia_ontology_adapter`) +
normalization (`nvidia_normalization`) into `agent_bazaar.ontology.generator`'s
NVIDIA-only gate. `agent_bazaar` cannot import `app`, so conversion + injection
live here.

NVIDIA is the mandatory sole generator; no local LLM/heuristic/seed fallback.
No fabricated definitions/relationships/units/confidence. Unknown concepts are
external; unknown `data_type` defaults to `string` **only because
`ConceptProposal` requires a value and NVIDIA concepts are not single typed
columns** (not a claim NVIDIA asserted it; flagged, not fabricated semantic).
NOT concept-level KG insertion; that is the governed promotion pipeline.
"""

from __future__ import annotations

from typing import Any

from agent_bazaar.config import Settings
from agent_bazaar.ontology.generator import ConceptProposal, DomainLayer, generate_domain_layer
from agent_bazaar.ontology.governance import OntologyProposal, ProposalKind
from app.integration.nvidia_normalization import normalize_proposals
from app.integration.nvidia_ontology_adapter import generate_proposals

_DATA_TYPES = {"float", "integer", "string", "boolean", "date", "datetime", "object", "array"}


def _norm(p: OntologyProposal) -> dict[str, Any]:
    return (p.payload or {}).get("normalized", {})


def nvidia_proposals_to_concept_proposals(proposals: list[OntologyProposal]) -> list[ConceptProposal]:
    """Convert NVIDIA `OntologyProposal`s to `ConceptProposal`s; don't invent semantics."""
    # Collect synonyms per concept (NVIDIA emits SYNONYM separately; verbatim).
    synonyms: dict[str, list[str]] = {}
    for p in proposals:
        if p.kind is ProposalKind.SYNONYM:
            concept = str(_norm(p).get("concept") or (p.payload or {}).get("concept") or "")
            syn = str(_norm(p).get("synonym") or p.subject or "").strip()
            if concept and syn:
                synonyms.setdefault(concept, []).append(syn)

    out: list[ConceptProposal] = []
    for p in proposals:
        if p.kind is not ProposalKind.CONCEPT:
            continue
        n = _norm(p)
        name = str(n.get("concept") or p.subject).strip()
        if not name:
            continue
        raw_dt = str((p.payload or {}).get("data_type") or n.get("data_type") or "").lower()
        data_type = raw_dt if raw_dt in _DATA_TYPES else "string"
        aliases = list(n.get("aliases") or (p.payload or {}).get("aliases") or [])
        aliases.extend(synonyms.get(name, []))
        # de-dup, preserve order; don't invent aliases
        seen: set[str] = set()
        aliases = [a for a in aliases if a and not (a.lower() in seen or seen.add(a.lower()))]
        unit_family = n.get("unit_family") or (p.payload or {}).get("unit_family")
        default_unit = n.get("unit") or n.get("default_unit") or (p.payload or {}).get("default_unit")
        parents = list(n.get("parents") or (p.payload or {}).get("parents") or ["Concept"])
        definition = str(
            (p.payload or {}).get("description") or n.get("definition") or (p.payload or {}).get("definition") or ""
        )
        out.append(
            ConceptProposal(
                label=name,
                data_type=data_type,  # type: ignore[arg-type]
                parents=parents or ["Concept"],
                unit_family=unit_family,  # sanitized downstream; not invented
                default_unit=default_unit,  # type: ignore[arg-type]
                aliases=aliases,
                definition=definition,  # verbatim NVIDIA description or empty; not invented
            )
        )
    return out


def generate_domain_layer_nvidia(
    *,
    databases: list[str],
    samples: list[dict[str, Any]] | None = None,
    settings: Settings | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    violation_log_path: str | None = None,
    transport: Any | None = None,
) -> DomainLayer:
    """NVIDIA-only generation: fetch NVIDIA + normalize + validate. No local fallback."""
    field_samples = samples or []

    def nvidia_generate(*, field_samples, databases, base_url, api_key):  # noqa: ANN001
        artifact_result = generate_proposals(
            databases=list(databases or []), base_url=base_url, api_key=api_key, transport=transport
        )
        normalized = normalize_proposals(artifact_result.proposals).proposals
        return nvidia_proposals_to_concept_proposals(normalized)

    return generate_domain_layer(
        field_samples,
        nvidia_generate=nvidia_generate,
        databases=list(databases),
        base_url=base_url,
        api_key=api_key,
        settings=settings,
        violation_log_path=violation_log_path,
    )
