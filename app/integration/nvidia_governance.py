"""Stage C — shared governance store + atomic promotion coordinator.

One canonical `OntologyGovernanceStore` instance is used for proposal creation,
state transitions, review, promotion and history. Promotion writes the real
`KgStore` first; only if SHACL passes is `PROMOTED` recorded. **Atomicity:**
`KgStore` applies on a candidate copy + `_commit`, and we snapshot `store.graph`
before; on any failure we restore the snapshot and do NOT mark `PROMOTED`.
Governance state + graph are kept consistent; if governance persistence fails,
graph is restored. No third migration system; no schema change. Provenance is
preserved; reviewer + version recorded; idempotent. No NVIDIA->KG; no silent
fallback; existing approved KG remains readable.
"""

from __future__ import annotations

from typing import Any

from agent_bazaar.kg import KgStore
from agent_bazaar.ontology.governance import OntologyGovernanceStore, ProposalState
from app.integration.nvidia_promotion import PromotionBlocked, promote


def apply_promotion(
    *,
    kg_store: KgStore,
    governance: OntologyGovernanceStore,
    proposal_id: str,
    tool_id: str | None = None,
    version: str | None = None,
    reviewer: str | None = None,
) -> dict[str, Any]:
    """Promote a human-approved proposal atomically; NOT marked promoted on failure."""
    proposal = governance.get(proposal_id)
    if proposal is None:
        raise PromotionBlocked(f"unknown proposal {proposal_id}")
    if proposal.state is not ProposalState.HUMAN_APPROVED:
        raise PromotionBlocked(f"not human-approved (state={proposal.state.value})")

    who = reviewer or proposal.provenance.reviewer or "human"
    prev_graph = kg_store._candidate()  # snapshot for rollback
    try:
        result = promote(kg_store, proposal, tool_id=tool_id, version=version, reviewer=who)
        if not result.get("kg_writes"):
            # nothing changed in KG; still record promotion outcome honestly (noop already present)
            pass
        governance.transition(proposal_id, ProposalState.PROMOTED, actor=who, reason=result.get("action", "promoted"))
    except Exception:
        kg_store.graph = prev_graph  # restore; do not mark promoted
        raise
    return {"proposal_id": proposal_id, "promoted": True, "reviewer": who, "version": version, "result": result}
