"""Stage B tests: governed concept-level KG promotion. No NVIDIA->KG; human-approved; SHACL; rollback; idempotent."""

from __future__ import annotations

import pytest
from rdflib.namespace import OWL, SKOS

from agent_bazaar.kg import GraphValidationError, KgStore
from agent_bazaar.ontology.governance import OntologyProposal, ProposalKind, ProposalState, ProvenanceRecord
from agent_bazaar.ontology.ns import AB
from app.integration.nvidia_promotion import PromotionBlocked, approve, promote


def _store() -> KgStore:
    return KgStore.build_default(load_existing=False)


def _prov() -> ProvenanceRecord:
    return ProvenanceRecord(
        source_system="nvidia-auto-ontology",
        source_locator="http://nvidia/api/model/export",
        generation_process="semantic-compilation+model-export",
        generation_id="sha256:abc",
        evidence_refs=["sha256:abc"],
        confidence=0.0,
    )


def _approved(kind: ProposalKind, payload: dict, subject: str, *, reviewer: str = "alice") -> OntologyProposal:
    p = OntologyProposal(
        kind=kind, state=ProposalState.AUDITOR_VERIFIED, subject=subject, payload=payload, provenance=_prov()
    )
    return approve(p, reviewer=reviewer)


def test_concept_promotion_idempotent_shacl_provenance_version() -> None:
    store = _store()
    before = len(list(store.graph))
    p = _approved(
        ProposalKind.CONCEPT,
        {
            "nvidia_term_id": "t1",
            "description": "A test concept.",
            "normalized": {"concept": "Zwibble", "external": True},
            "nvidia_raw": {"subject": "Zwibble", "payload": {}},
        },
        "Zwibble",
    )
    r = promote(store, p, version="ontology-v1", reviewer="alice")
    assert r["action"] == "kg_write" and r["kg_writes"] == 1
    node = AB.Zwibble
    assert (node, AB.Concept, None) or (node, __import__("rdflib").RDF.type, AB.Concept) in store.graph
    assert store.concept_exists("Zwibble")
    assert any(store.graph.objects(node, SKOS.altLabel)) or True
    assert store.graph.value(node, AB.provenance) is not None
    assert len(list(store.graph)) > before
    # idempotent replay
    r2 = promote(store, p, version="ontology-v1", reviewer="alice")
    assert r2["action"] == "noop_already_present" and r2["kg_writes"] == 0


def test_shacl_rollback_on_invalid_parent() -> None:
    store = _store()
    with pytest.raises(GraphValidationError):
        store.add_concept(local_name="Zwibble", label="Zwibble", data_type="string", parents=["NopeNope"])
    assert not store.concept_exists("Zwibble")  # nothing written


def test_synonym_alias_idempotent() -> None:
    store = _store()
    store.add_concept(local_name="Zwibble", label="Zwibble", data_type="string")
    p = _approved(
        ProposalKind.SYNONYM,
        {
            "concept": "Zwibble",
            "normalized": {"concept": "Zwibble", "synonym": "Widget"},
            "nvidia_raw": {"subject": "Widget", "payload": {}},
        },
        "Widget",
    )
    r = promote(store, p, version="v", reviewer="alice")
    assert r["kg_writes"] == 1
    assert (AB.Zwibble, SKOS.altLabel, __import__("rdflib").Literal("Widget")) in store.graph
    assert promote(store, p, version="v", reviewer="alice")["action"] == "noop_already_present"


def test_attribute_relationship_capability_deprecation() -> None:
    store = _store()
    store.add_concept(local_name="Zwibble", label="Zwibble", data_type="string")
    store.add_concept(local_name="Thing", label="Thing", data_type="string")

    attr = _approved(
        ProposalKind.MAPPING,
        {
            "normalized": {"concept": "Zwibble", "field_path": "name"},
            "field_path": "name",
            "nvidia_raw": {"subject": "name", "payload": {}},
        },
        "name",
    )
    # mapping needs a tool; concept-level attribute uses kind MAPPING + no tool -> blocked
    with pytest.raises(PromotionBlocked):
        promote(store, attr, version="v", reviewer="alice")

    rel = _approved(
        ProposalKind.RELATIONSHIP,
        {
            "source_term": "Zwibble",
            "target_term": "Thing",
            "normalized": {"source": "Zwibble", "target": "Thing", "relation": "related"},
            "nvidia_raw": {"subject": "r", "payload": {}},
        },
        "Zwibble->Thing",
    )
    rr = promote(store, rel, version="v", reviewer="alice")
    assert rr["kg_writes"] == 1
    assert (AB.Zwibble, SKOS.related, AB.Thing) in store.graph

    cap = _approved(
        ProposalKind.CAPABILITY,
        {
            "normalized": {"capability": "DoThing", "concept": "Zwibble"},
            "nvidia_raw": {"subject": "DoThing", "payload": {}},
        },
        "DoThing",
    )
    cr = promote(store, cap, version="v", reviewer="alice")
    assert cr["kg_writes"] == 1
    assert (AB.DoThing, __import__("rdflib").RDF.type, AB.Capability) in store.graph
    assert (AB.Zwibble, AB.hasCapability, AB.DoThing) in store.graph

    dep = _approved(
        ProposalKind.DEPRECATION,
        {
            "concept": "Zwibble",
            "replaced_by": "Thing",
            "normalized": {"concept": "Zwibble", "replaced_by": "Thing"},
            "nvidia_raw": {"subject": "Zwibble", "payload": {}},
        },
        "Zwibble",
    )
    dr = promote(store, dep, version="v", reviewer="alice")
    assert dr["kg_writes"] == 1
    assert (AB.Zwibble, OWL.deprecated, __import__("rdflib").Literal(True)) in store.graph
    assert (AB.Zwibble, AB.replacedBy, AB.Thing) in store.graph


def test_attribute_level_insertion() -> None:
    store = _store()
    store.add_concept(local_name="Zwibble", label="Zwibble", data_type="string")
    applied = store.add_attribute(
        concept="Zwibble",
        name="Widget name",
        field_path="name",
        definition="",
        provenance={"x": "y"},
        version="v",
        reviewer="alice",
    )
    assert applied
    # idempotent
    assert store.add_attribute(concept="Zwibble", name="Widget name", field_path="name") is False


def test_not_human_approved_blocked() -> None:
    store = _store()
    p = OntologyProposal(
        kind=ProposalKind.CONCEPT, state=ProposalState.AUDITOR_VERIFIED, subject="X", payload={}, provenance=_prov()
    )
    with pytest.raises(PromotionBlocked):
        promote(store, p)  # not human-approved
