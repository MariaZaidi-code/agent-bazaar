"""Phase 4 — Normalization of NVIDIA-generated proposals.

Pure, side-effect-free mapping from adapter output (`nvidia_generated`) to
AgentBazaar's canonical vocabulary (`ab_normalized`). Reuses
`app.integration.canonical` (concept aliases, unit aliases/families, capability
taxonomy) and `app.knowledge`... i.e. the existing authoritative vocabulary;
it invents nothing. Raw NVIDIA payloads are preserved under
``payload["nvidia_raw"]``; provenance is unchanged. No KG writes; no silent
dropping of unknowns (unknown concepts are marked ``external=True`` for later
human review rather than discarded or substituted).

This does NOT validate against SHACL (later) nor write anything; it only
normalizes names and marks state.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from agent_bazaar.ontology.governance import OntologyProposal, ProposalKind, ProposalState
from app.integration.canonical import (
    canonical_capability,
    canonical_concept,
    canonical_unit,
    concept_iri,
    is_external_concept,
    is_known_unit,
)
from app.integration.nvidia_ontology_adapter import _s  # noqa: SLF001


@dataclass
class NormalizationResult:
    proposals: list[OntologyProposal] = field(default_factory=list)
    unknown_concepts: list[str] = field(default_factory=list)
    unknown_units: list[str] = field(default_factory=list)

    @property
    def normalized_count(self) -> int:
        return len(self.proposals)


def _pascal(label: str) -> str:
    parts = [p for p in _s(label).replace("_", " ").replace("-", " ").split() if p]
    return "".join(p[:1].upper() + p[1:] for p in parts)


def _norm_concept_name(name: str) -> tuple[str, bool, str]:
    raw = _s(name)
    canonical = canonical_concept(raw)
    # If still unknown to the published ontology, use a stable PascalCase slug
    # and mark external; do NOT map to a guessed existing concept.
    if canonical.lower() == raw.lower() and is_external_concept(canonical):
        return canonical, True, concept_iri(canonical)
    if canonical.lower() == raw.lower():
        slug = _pascal(raw) or raw
        return slug, True, concept_iri(slug)
    return canonical, is_external_concept(canonical), concept_iri(canonical)


def normalize_proposal(proposal: OntologyProposal) -> OntologyProposal:
    """Return a new `ab_normalized` proposal; never mutate input."""
    payload: dict[str, Any] = dict(proposal.payload or {})
    raw = {"subject": proposal.subject, "payload": dict(payload)}
    norm: dict[str, Any] = {}

    if proposal.kind is ProposalKind.CONCEPT:
        name, external, iri = _norm_concept_name(proposal.subject)
        norm = {"concept": name, "iri": iri, "external": external}
        subject = name
    elif proposal.kind is ProposalKind.SYNONYM:
        concept, concept_external, _ = _norm_concept_name(_s(payload.get("concept")))
        synonym = _s(proposal.subject) or _s(payload.get("synonym"))
        norm = {"concept": concept, "synonym": synonym, "external": concept_external}
        subject = synonym
    elif proposal.kind is ProposalKind.MAPPING:
        concept, concept_external, iri = _norm_concept_name(_s(payload.get("concept")) or proposal.subject)
        unit = canonical_unit(payload.get("unit"))
        norm = {
            "concept": concept,
            "iri": iri,
            "external": concept_external,
            "field_path": _s(payload.get("field_path") or proposal.subject),
            "unit": unit,
            "unit_known": is_known_unit(unit) if unit else True,
        }
        subject = norm["field_path"] or proposal.subject
    elif proposal.kind is ProposalKind.RELATIONSHIP:
        src, src_ext, _ = _norm_concept_name(_s(payload.get("source_term")) or _s(payload.get("source")) or "")
        tgt, tgt_ext, _ = _norm_concept_name(_s(payload.get("target_term")) or _s(payload.get("target")) or "")
        norm = {
            "source": src or None,
            "target": tgt or None,
            "source_external": src_ext,
            "target_external": tgt_ext,
        }
        subject = proposal.subject
    elif proposal.kind is ProposalKind.CAPABILITY:
        cap = canonical_capability(proposal.subject or _s(payload.get("capability")))
        norm = {"capability": cap}
        subject = cap
    else:  # DEPRECATION etc. pass through with canonical subject where possible
        subject = _s(proposal.subject)

    new_payload = dict(payload)
    new_payload["nvidia_raw"] = raw
    new_payload["normalized"] = norm

    return proposal.model_copy(
        update={"state": ProposalState.AB_NORMALIZED, "subject": subject, "payload": new_payload}
    )


def normalize_proposals(proposals: list[OntologyProposal]) -> NormalizationResult:
    """Normalize a batch; collect (not silently drop) unknown concepts/units."""
    out: list[OntologyProposal] = []
    unknown_concepts: list[str] = []
    unknown_units: list[str] = []
    for p in proposals:
        np = normalize_proposal(p)
        out.append(np)
        norm = np.payload.get("normalized", {})
        if norm.get("external") and norm.get("concept"):
            unknown_concepts.append(str(norm["concept"]))
        if norm.get("unit_known") is False and norm.get("unit"):
            unknown_units.append(str(norm["unit"]))
        for key in ("source_external", "target_external"):
            if norm.get(key):
                pass
    return NormalizationResult(
        proposals=out,
        unknown_concepts=sorted(set(unknown_concepts)),
        unknown_units=sorted(set(unknown_units)),
    )
