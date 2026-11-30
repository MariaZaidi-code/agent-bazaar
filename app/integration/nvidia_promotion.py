"""Phase 6 + Stage B — human review + controlled KG promotion.

Nothing reaches the authoritative KG automatically. A normalized, Mapper-checked,
auditor-verified proposal must first be explicitly **human-approved** by a named
reviewer. Only then may `promote` be called. Promotion uses **existing `KgStore`
operations** under **SHACL** validation; `KgStore` rolls back on
`GraphValidationError`, surfaced as `PromotionBlocked`. We never fabricate
success, never bypass human approval, and never let NVIDIA write KG. NVIDIA
output is recorded as *provenance*, not a KG write by NVIDIA.

Stage B — controlled promotion now covers, all human-approved + SHACL +
transactional + idempotent + provenance-preserving:
  * concepts (`KgStore.add_concept`)
  * synonyms / aliases (`KgStore.add_synonym`, SKOS.altLabel)
  * attributes (`KgStore.add_attribute`, AB.ColumnAttribute)
  * semantic relationships (`KgStore.add_relationship`, rdfs:subClassOf / skos:related)
  * capabilities (`KgStore.add_capability`, AB.Capability + AB.hasCapability)
  * deprecations + replacements (`KgStore.deprecate_concept`, OWL.deprecated + AB.replacedBy)
  * mappings (`KgStore.update_mapping`, existing)
No SHACL weakening. No invented definitions/units/confidence. Unknown concepts
are not silently inserted for mappings. No third migration system; no schema
change here. (Shared live governance store + atomicity with governance state is
Stage C; this stage preserves KG rollback + proposal history + provenance.)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from agent_bazaar.kg import GraphValidationError, KgStore
from agent_bazaar.ontology.governance import (
    OntologyProposal,
    ProposalEvent,
    ProposalKind,
    ProposalState,
)


class PromotionBlocked(RuntimeError):
    """Promotion refused (not human-approved, unknown target, SHACL failure, ...)."""


@dataclass
class PromotionResult:
    promoted: list[OntologyProposal] = field(default_factory=list)
    review_only: list[OntologyProposal] = field(default_factory=list)
    kg_writes: int = 0
    details: list[dict[str, Any]] = field(default_factory=list)


def approve(proposal: OntologyProposal, *, reviewer: str, note: str = "") -> OntologyProposal:
    """Record a human approval. Requires `auditor_verified`; never auto-promotes."""
    if not reviewer.strip():
        raise PromotionBlocked("reviewer identity is required for human approval")
    if proposal.state is not ProposalState.AUDITOR_VERIFIED:
        raise PromotionBlocked(f"cannot approve from state {proposal.state.value}; needs auditor_verified")
    ev = ProposalEvent(
        from_state=proposal.state,
        to_state=ProposalState.HUMAN_APPROVED,
        actor=reviewer,
        reason=note or "human approved",
    )
    prov = proposal.provenance.model_copy(update={"reviewer": reviewer, "reviewed_at": datetime.now(UTC)})
    return proposal.model_copy(
        update={"state": ProposalState.HUMAN_APPROVED, "history": list(proposal.history) + [ev], "provenance": prov}
    )


def reject(proposal: OntologyProposal, *, reviewer: str, reason: str = "") -> OntologyProposal:
    ev = ProposalEvent(from_state=proposal.state, to_state=ProposalState.REJECTED, actor=reviewer, reason=reason)
    return proposal.model_copy(update={"state": ProposalState.REJECTED, "history": list(proposal.history) + [ev]})


def _norm(proposal: OntologyProposal) -> dict[str, Any]:
    return (proposal.payload or {}).get("normalized", {})


def _payload(proposal: OntologyProposal) -> dict[str, Any]:
    return proposal.payload or {}


def _provenance(proposal: OntologyProposal, *, reviewer: str, version: str | None) -> dict[str, Any]:
    prov = proposal.provenance
    return {
        "source": "nvidia+auditor+human-approved",
        "who": reviewer,
        "why": "nvidia+auditor+human-approved",
        "status": "approved",
        "confidence": prov.confidence,  # honest; not invented
        "nvidia_source": prov.source_system,
        "source_system": prov.source_system,
        "source_locator": prov.source_locator,
        "generation_process": prov.generation_process,
        "generation_id": prov.generation_id,
        "evidence": list(prov.evidence_refs),
        "evidence_refs": list(prov.evidence_refs),
        "nvidia_term_id": _payload(proposal).get("nvidia_term_id") or _payload(proposal).get("nvidia_attribute_id"),
        "raw_artifact_sha256": _payload(proposal).get("raw_artifact_sha256") or prov.generation_id,
        "reviewer": reviewer,
        "verifier": prov.verifier,
        "proposal_id": proposal.proposal_id,
        "version": version,
    }


def promote(
    store: KgStore,
    proposal: OntologyProposal,
    *,
    tool_id: str | None = None,
    version: str | None = None,
    reviewer: str | None = None,
) -> dict[str, Any]:
    """Promote ONE human-approved proposal into KG via existing `KgStore` ops.

    Requires `human_approved`. `KgStore` applies on a candidate copy and
    commits only if SHACL passes; on `GraphValidationError` nothing is written
    (`PromotionBlocked`). Operations are idempotent (replays are no-ops).
    Provenance + version + reviewer are recorded. No silent fallback.
    """
    if proposal.state is not ProposalState.HUMAN_APPROVED:
        raise PromotionBlocked(f"not human-approved (state={proposal.state.value})")

    reviewer = reviewer or proposal.provenance.reviewer or "human"
    provenance = _provenance(proposal, reviewer=reviewer, version=version)
    norm = _norm(proposal)
    payload = _payload(proposal)
    concept = norm.get("concept") or payload.get("concept") or proposal.subject

    try:
        if proposal.kind is ProposalKind.CONCEPT:
            local_name = norm.get("concept") or proposal.subject
            local_name = str(local_name)
            label = str(payload.get("nvidia_raw", {}).get("subject") or local_name)
            applied = store.add_concept(
                local_name=local_name,
                label=label,
                data_type=str(payload.get("data_type") or norm.get("data_type") or "string"),
                parents=list(norm.get("parents") or payload.get("parents") or ["Concept"]),
                unit_family=norm.get("unit_family") or payload.get("unit_family"),
                default_unit=norm.get("unit") or norm.get("default_unit") or payload.get("default_unit"),
                aliases=list(norm.get("aliases") or payload.get("aliases") or []),
                definition=str(payload.get("description") or norm.get("definition") or payload.get("definition") or ""),
                provenance=provenance,
                version=version,
                reviewer=reviewer,
            )
            return {
                "action": "kg_write" if applied else "noop_already_present",
                "kind": "concept",
                "concept": local_name,
                "kg_writes": 1 if applied else 0,
                "version": version,
                "provenance_recorded": True,
            }

        if proposal.kind is ProposalKind.SYNONYM:
            concept_name = str(norm.get("concept") or payload.get("concept") or "")
            synonym = str(norm.get("synonym") or proposal.subject)
            if not concept_name:
                raise PromotionBlocked("synonym has no target concept")
            applied = store.add_synonym(
                concept=concept_name, synonym=synonym, provenance=provenance, version=version, reviewer=reviewer
            )
            return {
                "action": "kg_write" if applied else "noop_already_present",
                "kind": "synonym",
                "concept": concept_name,
                "synonym": synonym,
                "kg_writes": 1 if applied else 0,
                "version": version,
            }

        if proposal.kind is ProposalKind.MAPPING:
            field_path = norm.get("field_path") or payload.get("field_path") or proposal.subject
            unit = norm.get("unit") or payload.get("unit")
            tid = tool_id or payload.get("tool_id")
            if not concept:
                raise PromotionBlocked("mapping has no canonical concept")
            if not tid:
                raise PromotionBlocked("mapping has no target tool_id")
            if norm.get("external"):
                raise PromotionBlocked(
                    f"concept {concept!r} is not in the authoritative ontology; promote concept first"
                )
            applied = store.update_mapping(
                tid,
                str(field_path),
                str(concept),
                unit=unit,
                provenance={**provenance, "source": "correction", "who": reviewer, "status": "approved"},
            )
            if not applied:
                raise PromotionBlocked("KgStore.update_mapping did not apply; nothing promoted")
            return {
                "action": "kg_write",
                "kind": "mapping",
                "tool_id": tid,
                "field_path": field_path,
                "concept": concept,
                "kg_writes": 1,
                "version": version,
            }

        if proposal.kind is ProposalKind.RELATIONSHIP:
            source = norm.get("source") or payload.get("source_term") or payload.get("source") or ""
            target = norm.get("target") or payload.get("target_term") or payload.get("target") or ""
            relation = norm.get("relation") or payload.get("relation") or "related"
            if not source or not target:
                raise PromotionBlocked("relationship needs known source + target; not invented")
            applied = store.add_relationship(
                source=str(source),
                target=str(target),
                relation=str(relation),
                provenance=provenance,
                version=version,
                reviewer=reviewer,
            )
            return {
                "action": "kg_write" if applied else "noop_already_present",
                "kind": "relationship",
                "source": source,
                "target": target,
                "relation": relation,
                "kg_writes": 1 if applied else 0,
                "version": version,
            }

        if proposal.kind is ProposalKind.CAPABILITY:
            capability = str(norm.get("capability") or proposal.subject)
            concept_for = norm.get("concept") or payload.get("concept")
            applied = store.add_capability(
                capability=capability, concept=concept_for, provenance=provenance, version=version, reviewer=reviewer
            )
            return {
                "action": "kg_write" if applied else "noop_already_present",
                "kind": "capability",
                "capability": capability,
                "kg_writes": 1 if applied else 0,
                "version": version,
            }

        if proposal.kind is ProposalKind.DEPRECATION:
            replaced_by = (
                norm.get("superseded_by")
                or payload.get("superseded_by")
                or norm.get("replaced_by")
                or payload.get("replaced_by")
            )
            applied = store.deprecate_concept(
                concept=str(concept), replaced_by=replaced_by, provenance=provenance, version=version, reviewer=reviewer
            )
            return {
                "action": "kg_write" if applied else "noop_already_present",
                "kind": "deprecation",
                "concept": concept,
                "replaced_by": replaced_by,
                "kg_writes": 1 if applied else 0,
                "version": version,
            }

    except GraphValidationError as exc:
        raise PromotionBlocked(f"SHACL validation failed; KG rolled back: {exc}") from exc

    # Unknown kind -> review only; never silently written.
    return {"action": "review_only", "kind": proposal.kind.value, "subject": proposal.subject}
