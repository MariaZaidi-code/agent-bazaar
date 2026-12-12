"""Stage C tests: shared governance + atomic promotion."""

from __future__ import annotations

from agent_bazaar.kg import KgStore
from agent_bazaar.ontology.governance import (
    OntologyGovernanceStore,
    OntologyProposal,
    ProposalKind,
    ProposalState,
    ProvenanceRecord,
)
from app.integration.nvidia_governance import apply_promotion
from app.integration.nvidia_promotion import PromotionBlocked

CHAIN = (
    ProposalState.AB_NORMALIZED,
    ProposalState.VALIDATED_UNREVIEWED,
    ProposalState.AUDITOR_VERIFIED,
    ProposalState.HUMAN_APPROVED,
)


def _prov() -> ProvenanceRecord:
    return ProvenanceRecord(
        source_system="nvidia-auto-ontology", source_locator="x", generation_id="g", evidence_refs=["sha256:x"]
    )


def _gov(tmp_path) -> OntologyGovernanceStore:
    return OntologyGovernanceStore(tmp_path / "ledger.json")


def _concept_payload(parents=None) -> dict:
    return {
        "description": "d",
        "parents": parents,
        "normalized": {"concept": "Zwibble"},
        "nvidia_raw": {"subject": "Zwibble", "payload": {}},
    }


def _advance(gov: OntologyGovernanceStore, p: OntologyProposal) -> None:
    gov.submit(p)
    for st in CHAIN:
        gov.transition(p.proposal_id, st, actor="alice")


def test_apply_promotion_atomic_and_promoted(tmp_path) -> None:
    gov = _gov(tmp_path)
    kg = KgStore.build_default(load_existing=False)
    p = OntologyProposal(
        kind=ProposalKind.CONCEPT, state=ProposalState.NVIDIA_GENERATED, subject="Zwibble",
        payload=_concept_payload(), provenance=_prov(),
    )
    _advance(gov, p)

    r = apply_promotion(kg_store=kg, governance=gov, proposal_id=p.proposal_id, version="v1", reviewer="alice")
    assert r["promoted"] is True and r["result"]["kg_writes"] == 1
    assert kg.concept_exists("Zwibble")
    after = gov.get(p.proposal_id)
    assert after.state is ProposalState.PROMOTED
    assert after.history[-1].actor == "alice"
    assert after.provenance.source_system == "nvidia-auto-ontology"
    assert OntologyGovernanceStore(tmp_path / "ledger.json").get(p.proposal_id).state is ProposalState.PROMOTED


def test_atomic_rollback_not_marked_promoted(tmp_path) -> None:
    gov = _gov(tmp_path)
    kg = KgStore.build_default(load_existing=False)
    p = OntologyProposal(
        kind=ProposalKind.CONCEPT, state=ProposalState.NVIDIA_GENERATED, subject="Zwibble",
        payload=_concept_payload(parents=["NopeNope"]), provenance=_prov(),
    )
    _advance(gov, p)
    prev_count = len(list(kg.graph))

    try:
        apply_promotion(kg_store=kg, governance=gov, proposal_id=p.proposal_id, reviewer="alice")
        raise AssertionError("expected PromotionBlocked")
    except PromotionBlocked:
        pass
    assert not kg.concept_exists("Zwibble")
    assert len(list(kg.graph)) == prev_count
    assert gov.get(p.proposal_id).state is ProposalState.HUMAN_APPROVED


def test_requires_known_human_approved_proposal(tmp_path) -> None:
    gov = _gov(tmp_path)
    kg = KgStore.build_default(load_existing=False)
    try:
        apply_promotion(kg_store=kg, governance=gov, proposal_id="nope")
        raise AssertionError("expected PromotionBlocked")
    except PromotionBlocked:
        pass
