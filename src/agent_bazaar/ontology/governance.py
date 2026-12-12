"""Ontology proposal lifecycle, provenance and version governance.

This module is the foundation for governing generated ontology knowledge. It is
deliberately storage-agnostic: Phase 1 persists the ledger as a versioned JSON
file so no database schema change or migration is required. The active Alembic
tree is ``migrations/`` (alembic.ini points to it); later database persistence
should be added there, never as a third migration system.
"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import uuid4

from pydantic import BaseModel, Field, field_validator


class GovernanceError(ValueError):
    """Base error for ontology governance violations."""


class InvalidTransitionError(GovernanceError):
    """Raised when a proposal cannot move to the requested state."""


class ProposalKind(StrEnum):
    CONCEPT = "concept"
    SYNONYM = "synonym"
    RELATIONSHIP = "relationship"
    MAPPING = "mapping"
    CAPABILITY = "capability"
    DEPRECATION = "deprecation"


class ProposalState(StrEnum):
    NVIDIA_GENERATED = "nvidia_generated"
    AB_NORMALIZED = "ab_normalized"
    VALIDATED_UNREVIEWED = "validated_unreviewed"
    AUDITOR_VERIFIED = "auditor_verified"
    HUMAN_APPROVED = "human_approved"
    PROMOTED = "promoted"
    REJECTED = "rejected"
    DEPRECATED = "deprecated"
    REPLACED = "replaced"


ALLOWED_TRANSITIONS: dict[ProposalState, frozenset[ProposalState]] = {
    ProposalState.NVIDIA_GENERATED: frozenset({ProposalState.AB_NORMALIZED, ProposalState.REJECTED}),
    ProposalState.AB_NORMALIZED: frozenset({ProposalState.VALIDATED_UNREVIEWED, ProposalState.REJECTED}),
    ProposalState.VALIDATED_UNREVIEWED: frozenset({ProposalState.AUDITOR_VERIFIED, ProposalState.REJECTED}),
    ProposalState.AUDITOR_VERIFIED: frozenset({ProposalState.HUMAN_APPROVED, ProposalState.REJECTED}),
    ProposalState.HUMAN_APPROVED: frozenset({ProposalState.PROMOTED, ProposalState.DEPRECATED, ProposalState.REPLACED}),
    ProposalState.PROMOTED: frozenset({ProposalState.DEPRECATED, ProposalState.REPLACED}),
    ProposalState.REJECTED: frozenset(),
    ProposalState.DEPRECATED: frozenset(),
    ProposalState.REPLACED: frozenset(),
}


def _now() -> datetime:
    return datetime.now(UTC)


class ProvenanceRecord(BaseModel):
    source_system: str
    source_locator: str = ""
    generation_process: str = ""
    generation_id: str = ""
    model_ids: list[str] = Field(default_factory=list)
    confidence: float = 0.0
    evidence_refs: list[str] = Field(default_factory=list)
    generated_at: datetime = Field(default_factory=_now)
    verifier: str | None = None
    verified_at: datetime | None = None
    reviewer: str | None = None
    reviewed_at: datetime | None = None
    supersedes: str | None = None
    superseded_by: str | None = None

    @field_validator("confidence")
    @classmethod
    def check_confidence(cls, value: float) -> float:
        if not 0.0 <= value <= 1.0:
            raise ValueError("confidence must be between 0 and 1")
        return value

    @field_validator("source_system")
    @classmethod
    def check_source(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source_system is required for provenance")
        return value.strip()


class ProposalEvent(BaseModel):
    from_state: ProposalState | None
    to_state: ProposalState
    actor: str
    reason: str = ""
    timestamp: datetime = Field(default_factory=_now)


class OntologyProposal(BaseModel):
    proposal_id: str = Field(default_factory=lambda: uuid4().hex)
    kind: ProposalKind
    state: ProposalState = ProposalState.NVIDIA_GENERATED
    subject: str
    payload: dict[str, Any] = Field(default_factory=dict)
    provenance: ProvenanceRecord
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)
    history: list[ProposalEvent] = Field(default_factory=list)

    @field_validator("subject")
    @classmethod
    def check_subject(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("proposal subject is required")
        return value.strip()


class OntologyVersion(BaseModel):
    version_id: str
    created_at: datetime = Field(default_factory=_now)
    description: str = ""
    proposal_ids: list[str] = Field(default_factory=list)
    artifact_hashes: dict[str, str] = Field(default_factory=dict)
    based_on: str | None = None


class OntologyGovernanceStore:
    """File-backed ledger for ontology proposals and versions."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self._lock = threading.RLock()
        self._proposals: dict[str, OntologyProposal] = {}
        self._versions: dict[str, OntologyVersion] = {}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        for item in data.get("proposals", []):
            proposal = OntologyProposal.model_validate(item)
            self._proposals[proposal.proposal_id] = proposal
        for item in data.get("versions", []):
            version = OntologyVersion.model_validate(item)
            self._versions[version.version_id] = version

    def _save_locked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "proposals": [item.model_dump(mode="json") for item in self._proposals.values()],
            "versions": [item.model_dump(mode="json") for item in self._versions.values()],
        }
        temp = self.path.with_suffix(self.path.suffix + ".tmp")
        temp.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
        temp.replace(self.path)

    def submit(self, proposal: OntologyProposal) -> OntologyProposal:
        if proposal.state is not ProposalState.NVIDIA_GENERATED:
            raise GovernanceError("new proposals must start in nvidia_generated state")
        with self._lock:
            if proposal.proposal_id in self._proposals:
                raise GovernanceError(f"duplicate proposal id: {proposal.proposal_id}")
            self._proposals[proposal.proposal_id] = proposal
            self._save_locked()
            return proposal.model_copy(deep=True)

    def get(self, proposal_id: str) -> OntologyProposal | None:
        with self._lock:
            proposal = self._proposals.get(proposal_id)
            return proposal.model_copy(deep=True) if proposal is not None else None

    def list_proposals(
        self,
        *,
        state: ProposalState | None = None,
        kind: ProposalKind | None = None,
    ) -> list[OntologyProposal]:
        with self._lock:
            return [
                item.model_copy(deep=True)
                for item in self._proposals.values()
                if (state is None or item.state is state) and (kind is None or item.kind is kind)
            ]

    def transition(
        self,
        proposal_id: str,
        to_state: ProposalState,
        *,
        actor: str,
        reason: str = "",
    ) -> OntologyProposal:
        with self._lock:
            proposal = self._proposals.get(proposal_id)
            if proposal is None:
                raise KeyError(proposal_id)
            allowed = ALLOWED_TRANSITIONS.get(proposal.state, frozenset())
            if to_state not in allowed:
                raise InvalidTransitionError(f"cannot transition {proposal.state.value} -> {to_state.value}")
            event = ProposalEvent(
                from_state=proposal.state,
                to_state=to_state,
                actor=actor,
                reason=reason,
            )
            proposal.history.append(event)
            proposal.state = to_state
            proposal.updated_at = event.timestamp
            if to_state is ProposalState.AUDITOR_VERIFIED:
                proposal.provenance.verifier = actor
                proposal.provenance.verified_at = event.timestamp
            elif to_state is ProposalState.HUMAN_APPROVED:
                proposal.provenance.reviewer = actor
                proposal.provenance.reviewed_at = event.timestamp
            self._save_locked()
            return proposal.model_copy(deep=True)

    def replace(self, proposal: OntologyProposal) -> OntologyProposal:
        """Persist a caller-transformed copy (normalization/approval helpers).

        Existence is enforced; transition legality is the caller's job (the
        pure helpers in app.integration.nvidia_* validate preconditions).
        """
        with self._lock:
            if proposal.proposal_id not in self._proposals:
                raise KeyError(proposal.proposal_id)
            self._proposals[proposal.proposal_id] = proposal.model_copy(deep=True)
            self._save_locked()
            return proposal.model_copy(deep=True)

    def supersede(
        self,
        old_id: str,
        new_id: str,
        *,
        actor: str,
        reason: str = "superseded by approved replacement",
    ) -> None:
        with self._lock:
            old = self._proposals.get(old_id)
            new = self._proposals.get(new_id)
            if old is None or new is None:
                raise KeyError("both proposals must exist for supersession")
            self.transition(old_id, ProposalState.DEPRECATED, actor=actor, reason=reason)
            if new.state is ProposalState.HUMAN_APPROVED:
                self.transition(new_id, ProposalState.REPLACED, actor=actor, reason=reason)
            old.provenance.superseded_by = new_id
            new.provenance.supersedes = old_id
            self._save_locked()

    def create_version(
        self,
        version_id: str,
        *,
        description: str = "",
        proposal_ids: list[str] | None = None,
        artifact_hashes: dict[str, str] | None = None,
        based_on: str | None = None,
    ) -> OntologyVersion:
        with self._lock:
            if version_id in self._versions:
                raise GovernanceError(f"duplicate ontology version: {version_id}")
            for proposal_id in proposal_ids or []:
                if proposal_id not in self._proposals:
                    raise KeyError(proposal_id)
            version = OntologyVersion(
                version_id=version_id,
                description=description,
                proposal_ids=list(proposal_ids or []),
                artifact_hashes=dict(artifact_hashes or {}),
                based_on=based_on,
            )
            self._versions[version.version_id] = version
            self._save_locked()
            return version.model_copy(deep=True)

    def version(self, version_id: str) -> OntologyVersion | None:
        with self._lock:
            version = self._versions.get(version_id)
            return version.model_copy(deep=True) if version is not None else None

    def versions(self) -> list[OntologyVersion]:
        with self._lock:
            return [item.model_copy(deep=True) for item in self._versions.values()]

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return {
                "proposals": [item.model_dump(mode="json") for item in self._proposals.values()],
                "versions": [item.model_dump(mode="json") for item in self._versions.values()],
            }
