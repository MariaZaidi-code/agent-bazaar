"""Phase 7 NVIDIA->Mapper conversion tests (no KG writes; no mocked NVIDIA)."""

from __future__ import annotations

from agent_bazaar.ontology.governance import OntologyProposal, ProposalKind, ProposalState, ProvenanceRecord
from app.integration.nvidia_mapper import (
    build_normalized_spec_from_proposals,
    mapping_proposals_to_field_specs,
    nvidia_concepts,
)


def _prov() -> ProvenanceRecord:
    return ProvenanceRecord(source_system="nvidia-auto-ontology", source_locator="x", generation_id="g")


def _mapping(subject: str, concept: str, field_path: str) -> OntologyProposal:
    return OntologyProposal(
        kind=ProposalKind.MAPPING,
        state=ProposalState.AUDITOR_VERIFIED,
        subject=subject,
        payload={"concept": concept, "field_path": field_path, "normalized": {"concept": concept, "field_path": field_path}},
        provenance=_prov(),
    )


def _concept(name: str) -> OntologyProposal:
    return OntologyProposal(kind=ProposalKind.CONCEPT, state=ProposalState.AUDITOR_VERIFIED, subject=name, payload={}, provenance=_prov())


def test_mapping_proposals_become_field_specs() -> None:
    proposals = [_mapping("City Name", "City", "name"), _concept("City"), _mapping("Country", "Country", "country")]
    fields = mapping_proposals_to_field_specs(proposals)
    assert {f.field_path for f in fields} == {"name", "country"}
    # concepts are not tool fields
    assert all(f.field_path not in ("City",) for f in fields)
    assert nvidia_concepts(proposals) == ["City"]


def test_build_normalized_spec_only_from_nvidia_mappings() -> None:
    proposals = [_mapping("City Name", "City", "name"), _concept("City")]
    spec = build_normalized_spec_from_proposals(tool_id="t1", proposals=proposals)
    assert spec.tool_id == "t1"
    assert [f.path for f in spec.fields] == ["name"]
    assert spec.metadata["nvidia_concepts"] == ["City"]

