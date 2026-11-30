"""Phase 4 normalization tests (no KG writes; unknowns are surfaced, not dropped)."""

from __future__ import annotations

from pathlib import Path

import yaml

from agent_bazaar.ontology.governance import ProposalKind, ProposalState
from app.integration.nvidia_normalization import normalize_proposal, normalize_proposals
from app.integration.nvidia_ontology_adapter import NvidiaExportArtifact, adapt_export

FIXTURE = Path(__file__).parent / "fixtures" / "nvidia_auto_ontology_export.yaml"


def _artifact(raw: bytes) -> NvidiaExportArtifact:
    import hashlib

    return NvidiaExportArtifact(raw=raw, sha256=hashlib.sha256(raw).hexdigest(), content_type="x", source_locator="s")


def test_real_export_normalizes_to_ab_normalized() -> None:
    proposals = adapt_export(_artifact(FIXTURE.read_bytes()))
    res = normalize_proposals(proposals)
    assert res.proposals
    assert all(p.state is ProposalState.AB_NORMALIZED for p in res.proposals)
    # raw NVIDIA preserved
    assert all("nvidia_raw" in p.payload for p in res.proposals)
    # provenance untouched
    assert all(p.provenance.source_system == "nvidia-auto-ontology" for p in res.proposals)


def test_canonical_concept_alias_maps() -> None:
    p = adapt_export(_artifact(FIXTURE.read_bytes()))[0]
    # build a synthetic concept referencing a known alias to test mapping
    alias = p.model_copy(update={"kind": ProposalKind.CONCEPT, "subject": "CityName", "payload": {}})
    np = normalize_proposal(alias)
    assert np.payload["normalized"]["concept"] == "City"
    assert np.payload["nvidia_raw"]["subject"] == "CityName"


def test_unknown_concept_is_external_not_dropped_or_guessed() -> None:
    raw = yaml.safe_dump(
        {
            "data_layer": {"databases": [], "foreign_keys": [], "joins": []},
            "semantic_layer": {
                "terms": [{"id": "x", "name": "Quantum Frobnicate", "description": "", "synonyms": [], "represents": [], "columns_attributes": []}],
                "semantic_fks": [],
                "sql_attributes": [],
                "custom_analyses": [],
            },
            "zones": [],
        }
    ).encode()
    proposals = adapt_export(_artifact(raw))
    res = normalize_proposals(proposals)
    assert len(res.proposals) == 1  # not dropped
    n = res.proposals[0].payload["normalized"]
    assert n["external"] is True
    assert n["concept"] == "QuantumFrobnicate"  # stable slug, not a guessed real concept
    assert res.unknown_concepts == ["QuantumFrobnicate"]


def test_synonym_and_mapping_and_relationship_shapes() -> None:
    raw = yaml.safe_dump(
        {
            "data_layer": {"databases": [], "foreign_keys": [], "joins": []},
            "semantic_layer": {
                "terms": [
                    {
                        "id": "t",
                        "name": "City",
                        "description": "",
                        "synonyms": ["Municipality"],
                        "represents": [],
                        "columns_attributes": [{"id": "a", "name": "City Name", "description": "", "column_id": "c"}],
                    }
                ],
                "semantic_fks": [{"column_attribute_id": "a", "column_id": "c2", "use_in_join_paths": True}],
                "sql_attributes": [],
                "custom_analyses": [],
            },
            "zones": [],
        }
    ).encode()
    res = normalize_proposals(adapt_export(_artifact(raw)))
    kinds = {p.kind for p in res.proposals}
    assert ProposalKind.SYNONYM in kinds and ProposalKind.MAPPING in kinds and ProposalKind.RELATIONSHIP in kinds
    syn = next(p for p in res.proposals if p.kind is ProposalKind.SYNONYM)
    assert syn.payload["normalized"]["concept"] == "City"
    assert syn.payload["normalized"]["synonym"] == "Municipality"
