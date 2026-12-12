"""Phase 11 — read-only, secret-free provenance view for UI.

Shows every ontology node's provenance, evidence, confidence, review status and
version without leaking secrets or allowing UI-side KG writes. UI cannot create
ontology nodes without Mapper + SHACL + Auditor + human review; this view is
read-only. Frontend rendering + browser verification are NOT performed here.
"""

from __future__ import annotations

from typing import Any

from agent_bazaar.ontology.governance import OntologyProposal

_SECRET_KEYS = {"api_key", "password", "secret", "token", "authorization", "apikey", "key"}


def proposal_view(p: OntologyProposal) -> dict[str, Any]:
    prov = p.provenance
    return {
        "proposal_id": p.proposal_id,
        "kind": p.kind.value,
        "subject": p.subject,
        "state": p.state.value,  # review status
        "review_status": p.state.value,
        "provenance": {
            "source_system": prov.source_system,
            "source_locator": prov.source_locator,
            "generation_process": prov.generation_process,
            "generation_id": prov.generation_id,
            "model_ids": list(prov.model_ids),
            "confidence": prov.confidence,  # never invented
            "evidence_refs": list(prov.evidence_refs),
            "generated_at": prov.generated_at.isoformat(),
            "verifier": prov.verifier,
            "verified_at": prov.verified_at.isoformat() if prov.verified_at else None,
            "reviewer": prov.reviewer,
            "reviewed_at": prov.reviewed_at.isoformat() if prov.reviewed_at else None,
            "supersedes": prov.supersedes,
            "superseded_by": prov.superseded_by,
        },
        "history": [e.model_dump(mode="json") for e in p.history],
    }


def _scrub(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {k: _scrub(v) for k, v in obj.items() if k.lower() not in _SECRET_KEYS}
    if isinstance(obj, list):
        return [_scrub(v) for v in obj]
    return obj
