"""Phase 5 Auditor verification tests."""

from __future__ import annotations

from agent_bazaar.ontology.governance import OntologyProposal, ProposalKind, ProposalState, ProvenanceRecord
from app.integration.nvidia_auditor import verify_proposals


def _norm(**over) -> OntologyProposal:
    p = OntologyProposal(
        kind=ProposalKind.CONCEPT,
        state=ProposalState.AB_NORMALIZED,
        subject="City",
        payload={"nvidia_raw": {"subject": "City", "payload": {}}, "normalized": {"concept": "City"}},
        provenance=ProvenanceRecord(source_system="nvidia-auto-ontology", source_locator="x", generation_id="g", evidence_refs=["sha256:x"], confidence=0.0),
    )
    return p.model_copy(update=over)


def test_verified_when_evidence_and_provenance_complete() -> None:
    out = verify_proposals([_norm()], actor="auditor-test")
    assert len(out.verified) == 1 and not out.rejected
    p = out.verified[0]
    assert p.state is ProposalState.AUDITOR_VERIFIED
    assert p.provenance.verifier == "auditor-test"
    assert p.history[-1].to_state is ProposalState.AUDITOR_VERIFIED
    assert "nvidia_raw" in p.payload  # evidence preserved


def test_rejected_when_provenance_missing() -> None:
    bad = _norm(provenance=ProvenanceRecord(source_system="x", evidence_refs=[], source_locator="", generation_id=""))
    out = verify_proposals([bad])
    assert out.rejected and not out.verified
    assert any("evidence" in i for i in out.notes[out.rejected[0].proposal_id])


def test_rejected_when_raw_not_preserved() -> None:
    p = _norm(payload={"normalized": {"concept": "City"}})
    out = verify_proposals([p])
    assert out.rejected
    assert any("raw source payload" in i for i in out.notes[out.rejected[0].proposal_id])


def test_llm_judge_only_called_when_provided_and_cannot_fake_success() -> None:
    calls = {"n": 0}

    def judge(claim: str, evidence: str):
        calls["n"] += 1
        return (False, "unsupported")

    p = _norm()
    out = verify_proposals([p], llm_judge=judge)
    assert calls["n"] == 1
    assert out.rejected and not out.verified  # cannot override deterministic checks to fake success

    def boom(claim: str, evidence: str):
        raise RuntimeError("model down")

    out2 = verify_proposals([_norm()], llm_judge=boom)
    assert out2.rejected  # judge error -> not silent success

    # no judge -> no calls
    verify_proposals([_norm()], llm_judge=None)
    assert calls["n"] == 1
