"""Phase 5 â€” Auditor verification of normalized ontology proposals.

A distinct stage from Mapper validation and SHACL. This checks *evidence* and
*provenance integrity* before a human can review, preserving evidence. It does
NOT write to any KG, does NOT bypass human review, and does NOT silently
substitute a model. An optional LLM judge (`llm_judge`) may be supplied for
claim-level verification of textual evidence; it is only called when provided
and its result is recorded, never fabricated. AgentBazaar's `Auditor`/`AuditorBridge`
remains authoritative for tool-level claim verification (wired separately in
app.services); this module verifies ontology-proposal evidence.

Verification criteria (deterministic, all recorded):
  * state is `ab_normalized`
  * provenance.source_system non-empty; generation id/evidence present
  * confidence in [0,1] (never invented)
  * kind-specific minimal shape
  * raw NVIDIA payload preserved (normalization didn't drop evidence)

Output: new `auditor_verified` proposals (or rejected) with an appended event.
No human approval here.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from agent_bazaar.ontology.governance import (
    OntologyProposal,
    ProposalEvent,
    ProposalKind,
    ProposalState,
)

# A claim-level judge: given evidence text + claim, return (ok, note).
# `LLMJudgement` in AgentBazaar can back this; None disables claim-level checks.
LlmJudge = Callable[[str, str], "tuple[bool, str]"]


@dataclass
class VerificationOutcome:
    verified: list[OntologyProposal] = field(default_factory=list)
    rejected: list[OntologyProposal] = field(default_factory=list)
    notes: dict[str, list[str]] = field(default_factory=dict)


def _issues(p: OntologyProposal) -> list[str]:
    issues: list[str] = []
    if p.state is not ProposalState.AB_NORMALIZED:
        issues.append(f"expected state ab_normalized, got {p.state.value}")
    prov = p.provenance
    if not prov.source_system.strip():
        issues.append("missing provenance.source_system")
    if not (prov.generation_id or prov.evidence_refs or prov.source_locator):
        issues.append("no evidence references / generation id / source locator")
    if not (0.0 <= prov.confidence <= 1.0):
        issues.append("confidence out of [0,1]")
    if "nvidia_raw" not in (p.payload or {}):
        issues.append("raw source payload not preserved")
    # kind-specific minimal shape
    if p.kind is ProposalKind.CONCEPT and not p.subject.strip():
        issues.append("concept missing name")
    if p.kind is ProposalKind.SYNONYM and not (p.payload.get("concept") and p.payload.get("synonym")):
        issues.append("synonym missing concept or synonym")
    if p.kind is ProposalKind.MAPPING and not p.payload.get("concept"):
        issues.append("mapping missing concept")
    has_src = p.payload.get("source_term") or p.payload.get("column_attribute_id")
    has_src = has_src or (p.payload.get("normalized") or {}).get("source")
    if p.kind is ProposalKind.RELATIONSHIP and not has_src:
        issues.append("relationship missing source")
    return issues


def verify_proposals(
    proposals: list[OntologyProposal],
    *,
    actor: str = "auditor",
    llm_judge: LlmJudge | None = None,
) -> VerificationOutcome:
    """Verify evidence; produce `auditor_verified` (or rejected) proposals."""
    out = VerificationOutcome()
    for p in proposals:
        issues = _issues(p)
        note = ""
        if llm_judge is not None and not issues:
            evidence = p.provenance.source_locator + " " + ",".join(p.provenance.evidence_refs)
            claim = f"{p.kind.value}: {p.subject}"
            try:
                ok, jnote = llm_judge(claim, evidence)
                note = f"llm_judge={'ok' if ok else 'fail'}: {jnote}"
                if not ok:
                    issues.append("llm_judge rejected claim")
            except Exception as exc:  # noqa: BLE001 - judge failure is explicit, not silent success
                issues.append(f"llm_judge error: {exc}")
        if issues:
            out.rejected.append(p.model_copy(update={"state": ProposalState.REJECTED}))
            out.notes.setdefault(p.proposal_id, []).extend(issues)
        else:
            ev = ProposalEvent(
                from_state=p.state,
                to_state=ProposalState.AUDITOR_VERIFIED,
                actor=actor,
                reason=note or "evidence + provenance verified",
            )
            history = list(p.history) + [ev]
            prov = p.provenance.model_copy(update={"verifier": actor})
            out.verified.append(
                p.model_copy(update={"state": ProposalState.AUDITOR_VERIFIED, "history": history, "provenance": prov})
            )
            if note:
                out.notes.setdefault(p.proposal_id, []).append(note)
    return out


