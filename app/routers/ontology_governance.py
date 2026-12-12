"""Ontology provenance, version, impact + governed lifecycle API.

Read routes are open (secret-free views). Lifecycle mutations follow the
mandatory pipeline NVIDIA Auto Ontology -> Adapter -> Normalization ->
Mapper -> SHACL validation -> Auditor -> Human Review -> KG Promotion:
each route calls the real integration helpers, persists through the shared
OntologyGovernanceStore, and maps invalid transitions to 409, malformed
NVIDIA output to 422, and NVIDIA unavailability to 503. Approval and
promotion require a workspace administrator. No route lets NVIDIA output
reach the KG without human approval (promotion is the only KG write path).
"""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request

from agent_bazaar.ontology.governance import (
    GovernanceError,
    InvalidTransitionError,
    OntologyProposal,
    ProposalKind,
    ProposalState,
)
from app.integration.nvidia_normalization import normalize_proposals
from app.integration.nvidia_ontology_adapter import (
    NvidiaOntologyError,
    NvidiaOntologyUnavailable,
    generate_proposals,
)
from app.integration.nvidia_provenance_view import proposal_view
from app.platform import SESSION_COOKIE, WORKSPACE_COOKIE


def _governance(request: Request):  # noqa: ANN202
    app = request.app
    gov = getattr(app.state, "ontology_governance", None)
    if gov is None:
        services = getattr(app.state, "services", None)
        gov = getattr(services, "ontology_governance", None) if services is not None else None
    return gov


def _kg_store(request: Request):  # noqa: ANN202
    services = getattr(request.app.state, "services", None)
    knowledge = getattr(services, "knowledge", None) if services is not None else None
    return getattr(knowledge, "store", None) if knowledge is not None else None


def _session_user(request: Request) -> tuple[dict[str, Any] | None, str, bool]:
    services = getattr(request.app.state, "services", None)
    if services is None:
        return None, "", False
    user = services.platform.session_user(request.cookies.get(SESSION_COOKIE))
    if user is None:
        return None, "", False
    workspace_id = request.cookies.get(WORKSPACE_COOKIE) or services.platform.preferred_workspace(
        str(user["user_id"])
    )
    return user, workspace_id, True


def _require_user(request: Request) -> dict[str, Any]:
    user, _ws, authenticated = _session_user(request)
    if not authenticated or user is None:
        raise HTTPException(status_code=401, detail="Sign in to manage ontology proposals.")
    return user


def _require_admin(request: Request) -> dict[str, Any]:
    user = _require_user(request)
    services = request.app.state.services
    _u, workspace_id, _a = _session_user(request)
    is_admin = bool(user.get("is_admin")) or (
        services.platform.member_role(str(user["user_id"]), workspace_id) == "admin"
    )
    if not is_admin:
        raise HTTPException(status_code=403, detail="Workspace administrator access is required.")
    return user


def _actor(user: dict[str, Any]) -> str:
    return str(user.get("email") or user.get("user_id") or "user")


def _get_proposal(request: Request, proposal_id: str) -> OntologyProposal:
    store = _governance(request)
    proposal = store.get(proposal_id) if store is not None else None
    if proposal is None:
        raise HTTPException(status_code=404, detail="Ontology proposal not found.")
    return proposal


def register_ontology_routes(app: FastAPI) -> None:
    @app.get("/api/ontology/proposals")
    async def list_proposals(request: Request) -> dict[str, Any]:
        store = _governance(request)
        items = [proposal_view(p) for p in store.list_proposals()] if store is not None else []
        return {"proposals": items, "count": len(items), "read_only": True}

    @app.get("/api/ontology/version")
    async def ontology_versions(request: Request) -> dict[str, Any]:
        store = _governance(request)
        versions = [v.model_dump(mode="json") for v in store.versions()] if store is not None else []
        return {"versions": versions, "count": len(versions), "read_only": True}

    @app.get("/api/ontology/impact")
    async def ontology_impact(request: Request, subject: str) -> dict[str, Any]:
        from agent_bazaar.kg.impact import OntologyImpactAnalyzer

        kg = _kg_store(request)
        tools = kg.list_tools() if kg is not None and hasattr(kg, "list_tools") else []
        mappings: list[dict[str, Any]] = []
        report = OntologyImpactAnalyzer().analyze(subject, tools=list(tools), mappings=mappings)
        return {"impact": report.model_dump(mode="json"), "read_only": True}

    @app.get("/api/ontology/model-roles")
    async def ontology_model_roles(request: Request) -> dict[str, Any]:
        from app.integration.nvidia_model_roles import model_role_report

        report = model_role_report()
        return {**report, "read_only": True}

    @app.post("/api/ontology/generate")
    async def ontology_generate(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        _require_admin(request)
        store = _governance(request)
        if store is None:
            raise HTTPException(status_code=503, detail="Ontology governance store is unavailable.")
        submitted: list[dict[str, Any]] = []
        errors: list[str] = []
        raw_proposals = payload.get("proposals")
        databases = payload.get("databases")
        if isinstance(raw_proposals, list) and raw_proposals:
            proposals: list[OntologyProposal] = []
            for index, item in enumerate(raw_proposals):
                try:
                    proposal = OntologyProposal.model_validate(item)
                except Exception as exc:  # noqa: BLE001 - surfaced per-item, not fatal
                    errors.append(f"proposals[{index}]: {exc}")
                    continue
                if proposal.state is not ProposalState.NVIDIA_GENERATED:
                    errors.append(f"proposals[{index}]: must start in nvidia_generated state")
                    continue
                proposals.append(proposal)
        elif isinstance(databases, list) and databases:
            try:
                result = generate_proposals(databases=[str(d) for d in databases])
            except NvidiaOntologyUnavailable as exc:
                raise HTTPException(status_code=503, detail=str(exc)) from exc
            except NvidiaOntologyError as exc:
                raise HTTPException(status_code=422, detail=str(exc)) from exc
            proposals = result.proposals
        else:
            raise HTTPException(status_code=422, detail="Provide proposals[] or databases[].")
        for proposal in proposals:
            try:
                saved = store.submit(proposal)
                submitted.append(proposal_view(saved))
            except GovernanceError as exc:
                errors.append(str(exc))
        return {"proposals": submitted, "count": len(submitted), "errors": errors}

    @app.post("/api/ontology/proposals/{proposal_id}/normalize")
    async def ontology_normalize(proposal_id: str, request: Request) -> dict[str, Any]:
        _require_user(request)
        store = _governance(request)
        proposal = _get_proposal(request, proposal_id)
        result = normalize_proposals([proposal])
        normalized = result.proposals[0]
        # Persist normalized payload with the pre-transition state, then record
        # the governed transition (store would reject a self-transition).
        store.replace(normalized.model_copy(update={"state": proposal.state}))
        try:
            saved = store.transition(
                proposal_id, ProposalState.AB_NORMALIZED, actor="normalizer", reason="canonical normalization"
            )
        except InvalidTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {
            "proposal": proposal_view(saved),
            "unknown_concepts": result.unknown_concepts,
            "unknown_units": result.unknown_units,
        }

    @app.post("/api/ontology/proposals/{proposal_id}/validate")
    async def ontology_validate(proposal_id: str, request: Request) -> dict[str, Any]:
        _require_user(request)
        from app.integration.nvidia_auditor import _issues  # noqa: SLF001
        from app.integration.nvidia_mapper import run_mapper

        store = _governance(request)
        proposal = _get_proposal(request, proposal_id)
        if proposal.state is not ProposalState.AB_NORMALIZED:
            raise HTTPException(
                status_code=409,
                detail=f"cannot validate from state {proposal.state.value}; needs ab_normalized",
            )
        issues = _issues(proposal)
        mapper_note = ""
        if proposal.kind is ProposalKind.MAPPING:
            services = getattr(request.app.state, "services", None)
            mapper_obj = getattr(services, "mapper", None) if services is not None else None
            mapper_obj = getattr(mapper_obj, "mapper", None) or mapper_obj
            if mapper_obj is not None:
                outcome = run_mapper(
                    mapper_obj,
                    tool_id=str((proposal.payload or {}).get("tool_id") or "ontology-validation"),
                    proposals=[proposal],
                )
                if outcome.unmapped:
                    issues.extend(f"mapper unmapped field: {fp}" for fp in outcome.unmapped)
                elif outcome.result is not None:
                    mapper_note = f"mapper mapped {len(outcome.mapped_fields)} field(s)"
        if issues:
            raise HTTPException(status_code=422, detail={"errors": issues})
        try:
            saved = store.transition(
                proposal_id,
                ProposalState.VALIDATED_UNREVIEWED,
                actor="mapper",
                reason=mapper_note or "structural validation passed",
            )
        except InvalidTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"proposal": proposal_view(saved), "mapper": mapper_note}

    @app.post("/api/ontology/proposals/{proposal_id}/audit")
    async def ontology_audit(proposal_id: str, request: Request) -> dict[str, Any]:
        _require_user(request)
        from app.integration.nvidia_auditor import verify_proposals

        store = _governance(request)
        proposal = _get_proposal(request, proposal_id)
        if proposal.state is not ProposalState.VALIDATED_UNREVIEWED:
            raise HTTPException(
                status_code=409,
                detail=f"cannot audit from state {proposal.state.value}; needs validated_unreviewed",
            )
        # verify_proposals expects the ab_normalized stage for its shape checks;
        # validation already passed, so probe with a state-adjusted copy.
        probe = proposal.model_copy(update={"state": ProposalState.AB_NORMALIZED})
        outcome = verify_proposals([probe], actor="auditor")
        if outcome.verified:
            saved = store.transition(
                proposal_id, ProposalState.AUDITOR_VERIFIED, actor="auditor", reason="evidence + provenance verified"
            )
            return {"verified": True, "proposal": proposal_view(saved)}
        issues = outcome.notes.get(proposal_id) or ["verification failed"]
        saved = store.transition(
            proposal_id, ProposalState.REJECTED, actor="auditor", reason="; ".join(issues)
        )
        return {"verified": False, "issues": issues, "proposal": proposal_view(saved)}

    @app.post("/api/ontology/proposals/{proposal_id}/approve")
    async def ontology_approve(proposal_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user = _require_admin(request)
        from app.integration.nvidia_promotion import PromotionBlocked, approve

        store = _governance(request)
        proposal = _get_proposal(request, proposal_id)
        try:
            approved = approve(
                proposal,
                reviewer=_actor(user),
                note=str(payload.get("note") or "human approved"),
            )
        except PromotionBlocked as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        saved = store.replace(approved)
        return {"proposal": proposal_view(saved)}

    @app.post("/api/ontology/proposals/{proposal_id}/reject")
    async def ontology_reject(proposal_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user = _require_admin(request)
        store = _governance(request)
        _get_proposal(request, proposal_id)
        try:
            saved = store.transition(
                proposal_id,
                ProposalState.REJECTED,
                actor=_actor(user),
                reason=str(payload.get("reason") or "rejected by reviewer"),
            )
        except InvalidTransitionError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"proposal": proposal_view(saved)}

    @app.post("/api/ontology/proposals/{proposal_id}/promote")
    async def ontology_promote(proposal_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user = _require_admin(request)
        from app.integration.nvidia_governance import apply_promotion
        from app.integration.nvidia_promotion import PromotionBlocked

        store = _governance(request)
        _get_proposal(request, proposal_id)
        kg_store = _kg_store(request)
        if kg_store is None:
            raise HTTPException(status_code=503, detail="Knowledge graph store is unavailable.")
        try:
            result = apply_promotion(
                kg_store=kg_store,
                governance=store,
                proposal_id=proposal_id,
                tool_id=str(payload["tool_id"]) if payload.get("tool_id") else None,
                version=str(payload["version"]) if payload.get("version") else None,
                reviewer=_actor(user),
            )
        except PromotionBlocked as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"promotion": result, "proposal": proposal_view(store.get(proposal_id))}
