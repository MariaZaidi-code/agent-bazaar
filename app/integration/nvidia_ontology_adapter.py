"""AgentBazaar adapter for NVIDIA Auto Ontology output (Phase 3).

NVIDIA Auto Ontology is the **mandatory core ontology generation/enrichment
engine**. This adapter is intentionally thin, read-only and one-way:

    NVIDIA service
        -> this adapter captures the *raw* export artifact (+ sha256 + source
           version) for provenance
        -> maps NVIDIA output into AgentBazaar-normalized *proposals*
        -> downstream AgentBazaar stages (normalization, Mapper validation/
           repair, SHACL, Auditor, human review, controlled promotion) remain
           authoritative

This adapter **never** writes to KgStore / RdfToolGraph / RDF artifacts, **never**
calls a NVIDIA admin endpoint, and **never** silently falls back to a local
LLM or heuristic generator. If the NVIDIA service is unavailable or returns an
error, it raises :class:`NvidiaOntologyUnavailable`; if output cannot be parsed
it raises :class:`NvidiaOntologyError`. Callers must handle those explicitly.

Upstream is pinned. See :data:`PINNED_UPSTREAM_VERSION`. The service is run
isolated (its own Python 3.12 + Postgres + pgvector environment); AgentBazaar
itself stays Python 3.11 + SQLite.

Configuration (no hardcoded secrets; values come from the environment / caller):

* ``AB_NVIDIA_ONTOLOGY_URL``  - base URL of the managed NVIDIA service.
* ``AB_NVIDIA_ONTOLOGY_API_KEY`` - optional API key (sent as Bearer; never logged).

Only NVIDIA's *read* endpoints are called (here, ``POST /api/model/export`` is
used as a read of the generated ontology; MCP is read-only upstream). No admin
endpoints are exposed or called.
"""

from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass, field
from typing import Any

import httpx
import yaml

from agent_bazaar.ontology.governance import (
    OntologyProposal,
    ProposalKind,
    ProposalState,
    ProvenanceRecord,
)

# ---------------------------------------------------------------------------
# Pinned upstream
# ---------------------------------------------------------------------------

#: Verified upstream repository (Apache-2.0).
UPSTREAM_REPOSITORY = "https://github.com/NVIDIA/auto-ontology"

#: Pinned upstream version verified live in Phase 2.
#: Release tag ``v1.3.0`` (app version ``1.3.0``); pinned commit below.
PINNED_UPSTREAM_VERSION = "1.3.0"
PINNED_UPSTREAM_COMMIT = "672513177d4b1f77e0ab6c8da2f2a34f6ff07835"

#: Name recorded as provenance.source_system.
SOURCE_SYSTEM = "nvidia-auto-ontology"

#: Environment variable names (proposed canonical names for AgentBazaar).
ENV_NVIDIA_ONTOLOGY_URL = "AB_NVIDIA_ONTOLOGY_URL"
ENV_NVIDIA_ONTOLOGY_API_KEY = "AB_NVIDIA_ONTOLOGY_API_KEY"

#: AgentBazaar service identity forwarded to the NVIDIA private gateway.
_AB_SERVICE_USER = "agent-bazaar"

_DEFAULT_TIMEOUT_S = 60.0


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class NvidiaOntologyUnavailable(RuntimeError):
    """NVIDIA Auto Ontology is unavailable, not configured, or returned an error.

    Approved ontology already in the AgentBazaar KG stays readable; only *new*
    generation fails. Never caught and silently substituted with a local
    generator.
    """


class NvidiaOntologyError(RuntimeError):
    """NVIDIA returned output that cannot be parsed/mapped safely."""


# ---------------------------------------------------------------------------
# Raw artifact + proposal containers
# ---------------------------------------------------------------------------


@dataclass
class NvidiaExportArtifact:
    """The exact bytes NVIDIA returned, plus integrity + source facts."""

    raw: bytes
    sha256: str
    content_type: str
    source_locator: str
    upstream_version: str = PINNED_UPSTREAM_VERSION
    upstream_commit: str = PINNED_UPSTREAM_COMMIT

    @property
    def text(self) -> str:
        return self.raw.decode("utf-8")

    def provenance_base(self) -> dict[str, Any]:
        return {
            "source_system": SOURCE_SYSTEM,
            "source_locator": self.source_locator,
            "generation_process": "semantic-compilation+model-export",
            "generation_id": self.sha256,
            "model_ids": [],
            "confidence": 0.0,  # NVIDIA export does not assert a calibrated score.
        }


@dataclass
class AdapterResult:
    artifact: NvidiaExportArtifact
    proposals: list[OntologyProposal] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Fetching (read-only)
# ---------------------------------------------------------------------------


def fetch_nvidia_export(
    *,
    databases: list[str],
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT_S,
    transport: httpx.BaseTransport | None = None,
) -> NvidiaExportArtifact:
    """Fetch NVIDIA's generated ontology export as a raw artifact (read-only).

    Calls NVIDIA's non-admin export endpoint. Raises
    :class:`NvidiaOntologyUnavailable` on missing configuration, network error,
    timeout, or non-2xx. Never falls back to local generation.
    """
    resolved_base = (base_url or os.environ.get(ENV_NVIDIA_ONTOLOGY_URL, "") or "").strip().rstrip("/")
    if not resolved_base:
        raise NvidiaOntologyUnavailable(
            f"NVIDIA Auto Ontology is not configured; set {ENV_NVIDIA_ONTOLOGY_URL}"
        )
    if not databases:
        raise NvidiaOntologyUnavailable("at least one database id is required to request a NVIDIA export")

    key = api_key if api_key is not None else os.environ.get(ENV_NVIDIA_ONTOLOGY_API_KEY, "")
    headers = {
        "Content-Type": "application/json",
        "x-auto-ontology-user-id": _AB_SERVICE_USER,
    }
    if key:
        headers["Authorization"] = f"Bearer {key}"

    export_url = f"{resolved_base}/api/model/export"
    payload = {"databases": list(databases), "format": "auto_ontology", "include_ontology": False}

    try:
        client = httpx.Client(timeout=timeout, transport=transport)
        with client:
            resp = client.post(export_url, headers=headers, json=payload)
    except (httpx.HTTPError, httpx.TimeoutException) as exc:
        raise NvidiaOntologyUnavailable(f"could not reach NVIDIA Auto Ontology at {export_url}: {exc}") from exc

    if resp.status_code >= 400:
        raise NvidiaOntologyUnavailable(
            f"NVIDIA Auto Ontology export failed: HTTP {resp.status_code}"
        )

    raw = resp.content
    return NvidiaExportArtifact(
        raw=raw,
        sha256=hashlib.sha256(raw).hexdigest(),
        content_type=resp.headers.get("Content-Type", "application/x-yaml"),
        source_locator=export_url,
    )


# ---------------------------------------------------------------------------
# Mapping NVIDIA output -> AgentBazaar proposals
# ---------------------------------------------------------------------------


def _s(value: Any) -> str:
    return str(value or "").strip()


def _prov(artifact: NvidiaExportArtifact, base: dict[str, Any], extra_refs: list[str]) -> ProvenanceRecord:
    refs = [f"sha256:{artifact.sha256}", artifact.source_locator, *extra_refs]
    return ProvenanceRecord(**base, evidence_refs=refs)


def _load_yaml(artifact: NvidiaExportArtifact) -> dict[str, Any]:
    try:
        doc = yaml.safe_load(artifact.text)
    except yaml.YAMLError as exc:
        raise NvidiaOntologyError(f"could not parse NVIDIA export YAML: {exc}") from exc
    if not isinstance(doc, dict):
        raise NvidiaOntologyError("NVIDIA export did not contain a YAML mapping at the top level")
    return doc


def adapt_export(artifact: NvidiaExportArtifact) -> list[OntologyProposal]:
    """Map a raw NVIDIA export artifact to AgentBazaar ontology proposals.

    Pure and side-effect free. Emits (un-normalized) proposals in
    ``nvidia_generated`` state; downstream normalization + validation happen
    later. Never writes to any KG.
    """
    doc = _load_yaml(artifact)
    semantic = doc.get("semantic_layer")
    if not isinstance(semantic, dict):
        raise NvidiaOntologyError("NVIDIA export is missing semantic_layer")

    terms = semantic.get("terms")
    if not isinstance(terms, list):
        raise NvidiaOntologyError("NVIDIA export semantic_layer.terms is not a list")

    base = artifact.provenance_base()
    proposals: list[OntologyProposal] = []

    # Map column ids -> term name so relationships can name endpoints when known.
    column_to_term: dict[str, str] = {}
    attr_to_term: dict[str, str] = {}
    for term in terms:
        if not isinstance(term, dict):
            continue
        term_name = _s(term.get("name"))
        for attr in _attrs(term):
            attr_id = _s(attr.get("id"))
            column_id = _s(attr.get("column_id"))
            if attr_id:
                attr_to_term[attr_id] = term_name
            if column_id:
                column_to_term.setdefault(column_id, term_name)

    for term in terms:
        if not isinstance(term, dict):
            continue
        term_name = _s(term.get("name"))
        if not term_name:
            continue
        term_id = _s(term.get("id"))
        generation_status = _s(term.get("generation_status"))
        represents = [str(x) for x in (term.get("represents") or []) if _s(x)]

        concept_payload = {
            "nvidia_term_id": term_id,
            "name": term_name,
            "description": _s(term.get("description")),
            "generation_status": generation_status,
            "represents": represents,
            "raw_artifact_sha256": artifact.sha256,
        }
        proposals.append(
            OntologyProposal(
                kind=ProposalKind.CONCEPT,
                state=ProposalState.NVIDIA_GENERATED,
                subject=term_name,
                payload=concept_payload,
                provenance=_prov(artifact, base, [f"nvidia-term:{term_id}"]),
            )
        )

        # Synonym enrichment (NVIDIA emits verbatim aliases; it never guesses).
        for synonym in term.get("synonyms") or []:
            syn = _s(synonym)
            if not syn or syn.lower() == term_name.lower():
                continue
            proposals.append(
                OntologyProposal(
                    kind=ProposalKind.SYNONYM,
                    state=ProposalState.NVIDIA_GENERATED,
                    subject=syn,
                    payload={"concept": term_name, "synonym": syn, "nvidia_term_id": term_id},
                    provenance=_prov(artifact, base, [f"nvidia-term:{term_id}"]),
                )
            )

        # Column attributes -> mapping proposals (concept + source column).
        for attr in _attrs(term):
            attr_name = _s(attr.get("name"))
            if not attr_name:
                continue
            proposals.append(
                OntologyProposal(
                    kind=ProposalKind.MAPPING,
                    state=ProposalState.NVIDIA_GENERATED,
                    subject=attr_name,
                    payload={
                        "concept": term_name,
                        "field_path": attr_name,
                        "nvidia_attribute_id": _s(attr.get("id")),
                        "column_id": _s(attr.get("column_id")),
                        "description": _s(attr.get("description")),
                    },
                    provenance=_prov(artifact, base, [f"nvidia-attribute:{_s(attr.get('id'))}"]),
                )
            )

    # Relationship proposals from NVIDIA semantic FKs. We record endpoints
    # verbatim and resolve source/target terms only when unambiguous; we do not
    # assert a final RDF predicate here (that is Mapper's job downstream).
    semantic_fks = semantic.get("semantic_fks") or []
    if not isinstance(semantic_fks, list):
        raise NvidiaOntologyError("NVIDIA export semantic_layer.semantic_fks is not a list")
    for fk in semantic_fks:
        if not isinstance(fk, dict):
            continue
        attribute_id = _s(fk.get("column_attribute_id"))
        column_id = _s(fk.get("column_id"))
        source_term = attr_to_term.get(attribute_id, "")
        target_term = column_to_term.get(column_id, "")
        subject = f"{source_term or attribute_id}->{target_term or column_id}" or "relationship"
        proposals.append(
            OntologyProposal(
                kind=ProposalKind.RELATIONSHIP,
                state=ProposalState.NVIDIA_GENERATED,
                subject=subject,
                payload={
                    "column_attribute_id": attribute_id,
                    "column_id": column_id,
                    "use_in_join_paths": bool(fk.get("use_in_join_paths")),
                    "source_term": source_term or None,
                    "target_term": target_term or None,
                },
                provenance=_prov(artifact, base, [f"nvidia-semantic-fk:{attribute_id}:{column_id}"]),
            )
        )

    return proposals


def _attrs(term: dict[str, Any]) -> list[dict[str, Any]]:
    # NVIDIA's export spells this key ``columns_attributes`` (sic); accept both.
    attrs = term.get("columns_attributes")
    if attrs is None:
        attrs = term.get("column_attributes")
    if not isinstance(attrs, list):
        return []
    return [a for a in attrs if isinstance(a, dict)]


def adapt_artifact(artifact: NvidiaExportArtifact) -> AdapterResult:
    return AdapterResult(artifact=artifact, proposals=adapt_export(artifact))


def generate_proposals(
    *,
    databases: list[str],
    base_url: str | None = None,
    api_key: str | None = None,
    timeout: float = _DEFAULT_TIMEOUT_S,
    transport: httpx.BaseTransport | None = None,
) -> AdapterResult:
    """End-to-end: fetch NVIDIA export + map to AB proposals.

    There is deliberately **no** local fallback. NVIDIA unavailability raises
    :class:`NvidiaOntologyUnavailable`; malformed output raises
    :class:`NvidiaOntologyError`. The caller decides how to surface that.
    """
    artifact = fetch_nvidia_export(
        databases=databases,
        base_url=base_url,
        api_key=api_key,
        timeout=timeout,
        transport=transport,
    )
    return adapt_artifact(artifact)

