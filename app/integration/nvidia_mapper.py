"""Phase 7 â€” feed NVIDIA-enriched concepts/mappings into the authoritative Mapper.

NVIDIA output is *input*, never authoritative. We convert normalized NVIDIA
proposals into `FieldSpec`s / a `NormalizedSpec`, then run the real
`agent_bazaar.mapper.agent.MapperAgent` (own rules + correction memory +
staging/review queue; SHACL-validated `KgStore`; bounded repair). We do NOT
write to any KG here; `MapperAgent.map_spec` returns a `MapResult` without
persisting (persistence happens at human-approved controlled promotion, Phase
6). We do NOT bypass Mapper, and NVIDIA-only concepts do not override
Mapper's canonical ontology checks.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from agent_bazaar.ingestion.models import NormalizedSpec
from agent_bazaar.mapper.agent import MapperAgent
from agent_bazaar.messages.schema import FieldSpec, MapResult
from agent_bazaar.ontology.governance import OntologyProposal, ProposalKind

# Kinds we feed to Mapper. Concepts alone are not tool fields; mappings carry
# field_path + concept. NVIDIA concepts are passed as context for validation.
MAPPABLE_KINDS = {ProposalKind.MAPPING}


@dataclass
class MapperOutcome:
    result: MapResult | None
    mapped_fields: list[str] = field(default_factory=list)
    pending_review: list[str] = field(default_factory=list)
    unmapped: list[str] = field(default_factory=list)
    concept_context: list[str] = field(default_factory=list)


def mapping_proposals_to_field_specs(proposals: list[OntologyProposal]) -> list[FieldSpec]:
    """Convert normalized NVIDIA MAPPING proposals to `FieldSpec`s (no invention)."""
    fields: list[FieldSpec] = []
    for p in proposals:
        if p.kind not in MAPPABLE_KINDS:
            continue
        norm = (p.payload or {}).get("normalized", {})
        field_path = norm.get("field_path") or (p.payload or {}).get("field_path") or p.subject
        if not field_path:
            continue
        fields.append(
            FieldSpec(
                field_path=str(field_path),
                name=str(field_path).split(".")[-1],
                type="string",
                description=norm.get("concept") or (p.payload or {}).get("description") or "",
                direction="output",
            )
        )
    return fields


def nvidia_concepts(proposals: list[OntologyProposal]) -> list[str]:
    out: list[str] = []
    for p in proposals:
        if p.kind is ProposalKind.CONCEPT:
            out.append(p.subject)
    return sorted(set(out))


def build_normalized_spec_from_proposals(
    *, tool_id: str, proposals: list[OntologyProposal], source: str = "nvidia-auto-ontology"
) -> NormalizedSpec:
    """Build a NormalizedSpec whose fields come only from normalized NVIDIA mappings."""
    from agent_bazaar.ingestion.models import FieldInfo

    field_specs = mapping_proposals_to_field_specs(proposals)
    field_infos = [
        FieldInfo(
            path=f.field_path,
            name=f.name,
            type=f.type,
            description=f.description,
            direction=f.direction,
        )
        for f in field_specs
    ]
    return NormalizedSpec(
        tool_id=tool_id,
        source=source,
        title=tool_id,
        fields=field_infos,
        metadata={"nvidia_concepts": nvidia_concepts(proposals)},
    )


def run_mapper(
    mapper: MapperAgent,
    *,
    tool_id: str,
    proposals: list[OntologyProposal],
    source: str = "nvidia-auto-ontology",
) -> MapperOutcome:
    """Run the real MapperAgent on NVIDIA-derived fields. No KG writes here."""
    spec = build_normalized_spec_from_proposals(tool_id=tool_id, proposals=proposals, source=source)
    if not spec.fields:
        return MapperOutcome(result=None, concept_context=nvidia_concepts(proposals))
    result = mapper.map_spec(spec, tool_id=tool_id)
    mapped, pending, unmapped = [], [], []
    for fm in getattr(result, "mappings", []) or []:
        status = getattr(fm, "status", None)
        val = getattr(status, "value", status)
        field_path = getattr(fm, "field_path", "")
        if val in ("mapped", "repaired", "drift_remapped"):
            mapped.append(field_path)
        elif val == "pending_review":
            pending.append(field_path)
        elif val == "unmapped":
            unmapped.append(field_path)
    return MapperOutcome(
        result=result,
        mapped_fields=mapped,
        pending_review=pending,
        unmapped=unmapped,
        concept_context=nvidia_concepts(proposals),
    )

