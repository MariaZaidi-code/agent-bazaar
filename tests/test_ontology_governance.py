from __future__ import annotations

import pytest
from pydantic import ValidationError

from agent_bazaar.kg.impact import OntologyImpactAnalyzer
from agent_bazaar.models import MappedField, ToolRecord
from agent_bazaar.ontology.governance import (
    InvalidTransitionError,
    OntologyGovernanceStore,
    OntologyProposal,
    ProposalKind,
    ProposalState,
    ProvenanceRecord,
)


def _proposal(
    *,
    proposal_id: str = "prop-1",
    subject: str = "Temperature",
    kind: ProposalKind = ProposalKind.CONCEPT,
) -> OntologyProposal:
    return OntologyProposal(
        proposal_id=proposal_id,
        kind=kind,
        subject=subject,
        provenance=ProvenanceRecord(
            source_system="nvidia-auto-ontology",
            source_locator="catalog:app/data/tools.json",
            generation_process="semantic-compilation-test",
            generation_id="gen-1",
            model_ids=["local-model"],
            confidence=0.8,
            evidence_refs=["source:catalog"],
        ),
    )


def test_proposal_lifecycle_and_provenance_updates(tmp_path) -> None:
    store = OntologyGovernanceStore(tmp_path / "governance" / "ledger.json")
    proposal = store.submit(_proposal())
    assert proposal.state is ProposalState.NVIDIA_GENERATED

    for state in (
        ProposalState.AB_NORMALIZED,
        ProposalState.VALIDATED_UNREVIEWED,
        ProposalState.AUDITOR_VERIFIED,
        ProposalState.HUMAN_APPROVED,
    ):
        proposal = store.transition(proposal.proposal_id, state, actor="test-actor")

    assert proposal.state is ProposalState.HUMAN_APPROVED
    assert proposal.provenance.verifier == "test-actor"
    assert proposal.provenance.verified_at is not None
    assert proposal.provenance.reviewer == "test-actor"
    assert proposal.provenance.reviewed_at is not None
    assert [event.to_state for event in proposal.history] == [
        ProposalState.AB_NORMALIZED,
        ProposalState.VALIDATED_UNREVIEWED,
        ProposalState.AUDITOR_VERIFIED,
        ProposalState.HUMAN_APPROVED,
    ]


def test_invalid_transition_is_rejected(tmp_path) -> None:
    store = OntologyGovernanceStore(tmp_path / "ledger.json")
    proposal = store.submit(_proposal())
    with pytest.raises(InvalidTransitionError):
        store.transition(proposal.proposal_id, ProposalState.HUMAN_APPROVED, actor="test-actor")
    assert store.get(proposal.proposal_id).state is ProposalState.NVIDIA_GENERATED


def test_provenance_source_is_required() -> None:
    with pytest.raises(ValidationError):
        ProvenanceRecord(source_system="   ")


def test_ledger_persistence_and_versioning(tmp_path) -> None:
    path = tmp_path / "ledger.json"
    store = OntologyGovernanceStore(path)
    proposal = store.submit(_proposal())
    for state in (
        ProposalState.AB_NORMALIZED,
        ProposalState.VALIDATED_UNREVIEWED,
        ProposalState.AUDITOR_VERIFIED,
        ProposalState.HUMAN_APPROVED,
    ):
        store.transition(proposal.proposal_id, state, actor="test-actor")
    store.create_version(
        "ontology-v1",
        description="first governed snapshot",
        proposal_ids=[proposal.proposal_id],
        artifact_hashes={"ontology.ttl": "sha256:test"},
        based_on="baseline",
    )

    reloaded = OntologyGovernanceStore(path)
    assert reloaded.get(proposal.proposal_id).state is ProposalState.HUMAN_APPROVED
    assert reloaded.version("ontology-v1").artifact_hashes["ontology.ttl"] == "sha256:test"
    assert reloaded.snapshot()["proposals"][0]["proposal_id"] == proposal.proposal_id


def test_supersession_links_old_and_new_proposals(tmp_path) -> None:
    store = OntologyGovernanceStore(tmp_path / "ledger.json")
    for proposal_id, subject in (("old-1", "OldTemperature"), ("new-1", "Temperature")):
        store.submit(_proposal(proposal_id=proposal_id, subject=subject))
        for state in (
            ProposalState.AB_NORMALIZED,
            ProposalState.VALIDATED_UNREVIEWED,
            ProposalState.AUDITOR_VERIFIED,
            ProposalState.HUMAN_APPROVED,
        ):
            store.transition(proposal_id, state, actor="test-actor")

    store.supersede("old-1", "new-1", actor="test-actor")
    old = store.get("old-1")
    new = store.get("new-1")
    assert old.state is ProposalState.DEPRECATED
    assert new.state is ProposalState.REPLACED
    assert old.provenance.superseded_by == "new-1"
    assert new.provenance.supersedes == "old-1"


def test_impact_analysis_reports_affected_tools_and_mappings() -> None:
    tool = ToolRecord(
        tool_id="weather-tool",
        name="Weather",
        capabilities=["GetWeatherForecast"],
        inputs=[MappedField(field_path="input.city", concept="City")],
        outputs=[MappedField(field_path="output.temperature", concept="Temperature")],
    )
    mappings = [
        {"field_path": "output.temperature", "concept": "Temperature"},
        {"field_path": "input.city", "concept": "City"},
    ]
    report = OntologyImpactAnalyzer().analyze(
        "Temperature",
        tools=[tool],
        mappings=mappings,
        task_references=[{"task": "weather in Lahore", "capability": "Temperature"}],
    )
    assert report.affected_tools == ["weather-tool"]
    assert report.affected_mappings == ["output.temperature"]
    assert report.severity == "high"
    assert report.notes


def test_low_impact_when_nothing_depends_on_subject() -> None:
    report = OntologyImpactAnalyzer().analyze("UnknownConcept", tools=[], mappings=[])
    assert report.severity == "low"
    assert report.affected_tools == []
