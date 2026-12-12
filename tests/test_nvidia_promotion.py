"""Phase 6 human review + controlled promotion tests."""

from __future__ import annotations

from agent_bazaar.ontology.governance import OntologyProposal, ProposalKind, ProposalState, ProvenanceRecord
from app.integration.nvidia_promotion import PromotionBlocked, approve, reject


def _prov() -> ProvenanceRecord:
    return ProvenanceRecord(source_system="nvidia-auto-ontology", source_locator="x", generation_id="g")


def _verified(**over) -> OntologyProposal:
    p = OntologyProposal(
        kind=ProposalKind.MAPPING,
        state=ProposalState.AUDITOR_VERIFIED,
        subject="City Name",
        payload={"concept": "City", "field_path": "name", "normalized": {"concept": "City", "field_path": "name"}},
        provenance=_prov(),
    )
    return p.model_copy(update=over)


def test_approve_requires_auditor_verified_and_reviewer() -> None:
    p = _verified()
    out = approve(p, reviewer="alice", note="looks correct")
    assert out.state is ProposalState.HUMAN_APPROVED
    assert out.provenance.reviewer == "alice"
    assert out.history[-1].actor == "alice"

    try:
        approve(p, reviewer="  ")
        raise AssertionError("expected PromotionBlocked")
    except PromotionBlocked:
        pass

    try:
        approve(_verified(state=ProposalState.NVIDIA_GENERATED), reviewer="alice")
        raise AssertionError("expected PromotionBlocked")
    except PromotionBlocked:
        pass


def test_reject_records_event() -> None:
    out = reject(_verified(), reviewer="bob", reason="ambiguous")
    assert out.state is ProposalState.REJECTED
    assert out.history[-1].reason == "ambiguous"
