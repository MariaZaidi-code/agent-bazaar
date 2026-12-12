"""Phase 3 adapter tests.

The integration fixture ``tests/fixtures/nvidia_auto_ontology_export.yaml`` is a
**real** artifact captured from a live NVIDIA Auto Ontology backend (semantic
compilation of a sample SQLite catalog against Groq), not a mocked response.
No fabricated NVIDIA outputs are used. Unavailable-path tests use an HTTP
transport that produces an error, never a fake success body.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest
import yaml

from agent_bazaar.ontology.governance import ProposalKind, ProposalState
from app.integration.nvidia_ontology_adapter import (
    PINNED_UPSTREAM_COMMIT,
    PINNED_UPSTREAM_VERSION,
    SOURCE_SYSTEM,
    NvidiaExportArtifact,
    NvidiaOntologyError,
    NvidiaOntologyUnavailable,
    adapt_export,
    fetch_nvidia_export,
    generate_proposals,
)

FIXTURE = Path(__file__).parent / "fixtures" / "nvidia_auto_ontology_export.yaml"


def _artifact(raw: bytes) -> NvidiaExportArtifact:
    import hashlib

    return NvidiaExportArtifact(
        raw=raw,
        sha256=hashlib.sha256(raw).hexdigest(),
        content_type="application/x-yaml",
        source_locator="http://nvidia.internal/api/model/export",
    )


def test_real_export_maps_concepts_mappings_relationships() -> None:
    raw = FIXTURE.read_bytes()
    proposals = adapt_export(_artifact(raw))

    concepts = [p for p in proposals if p.kind is ProposalKind.CONCEPT]
    mappings = [p for p in proposals if p.kind is ProposalKind.MAPPING]
    rels = [p for p in proposals if p.kind is ProposalKind.RELATIONSHIP]

    assert {p.subject for p in concepts} == {"Air Quality Measurement", "City", "Weather Reading"}
    assert all(p.state is ProposalState.NVIDIA_GENERATED for p in proposals)
    assert mappings and rels

    # Provenance is faithful; nothing is fabricated.
    sample = concepts[0]
    assert sample.provenance.source_system == SOURCE_SYSTEM
    assert sample.provenance.generation_id
    assert any(ref.startswith("sha256:") for ref in sample.provenance.evidence_refs)
    assert sample.provenance.confidence == 0.0

    # NVIDIA concept name preserved; not silently rewritten to KG namespace.
    assert sample.subject in {"Air Quality Measurement", "City", "Weather Reading"}

    # Real generated relationships reference catalog ids; endpoints not over-asserted.
    assert all("column_attribute_id" in p.payload and "column_id" in p.payload for p in rels)


def test_synonyms_become_synonym_proposals() -> None:
    doc = {
        "data_layer": {"databases": [], "foreign_keys": [], "joins": []},
        "semantic_layer": {
            "terms": [
                {
                    "id": "t1",
                    "name": "Air Quality Measurement",
                    "description": "...",
                    "synonyms": ["AQI", "AQ meas", "Air Quality Measurement"],
                    "generation_status": "generated",
                    "represents": [],
                    "columns_attributes": [],
                }
            ],
            "semantic_fks": [],
            "sql_attributes": [],
            "custom_analyses": [],
        },
        "zones": [],
    }
    raw = yaml.safe_dump(doc).encode("utf-8")
    proposals = adapt_export(_artifact(raw))
    syns = [p for p in proposals if p.kind is ProposalKind.SYNONYM]
    # verbatim synonyms; concept name itself and duplicates dropped
    assert {p.subject for p in syns} == {"AQI", "AQ meas"}
    assert all(p.payload["concept"] == "Air Quality Measurement" for p in syns)


def test_malformed_export_raises() -> None:
    with pytest.raises(NvidiaOntologyError):
        adapt_export(_artifact(b"not: a nvidia export\nfoo: bar"))
    with pytest.raises(NvidiaOntologyError):
        adapt_export(_artifact(b"\x00\x01 not yaml mapping ["))


def test_pinned_upstream_recorded() -> None:
    assert PINNED_UPSTREAM_VERSION == "1.3.0"
    assert len(PINNED_UPSTREAM_COMMIT) == 40
    art = _artifact(FIXTURE.read_bytes())
    assert art.upstream_version == PINNED_UPSTREAM_VERSION
    assert art.upstream_commit == PINNED_UPSTREAM_COMMIT


def test_fetch_unavailable_when_not_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AB_NVIDIA_ONTOLOGY_URL", raising=False)
    with pytest.raises(NvidiaOntologyUnavailable):
        fetch_nvidia_export(databases=["db"], base_url="")


def test_fetch_unavailable_on_http_error_no_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503, text="down")

    transport = httpx.MockTransport(handler)
    with pytest.raises(NvidiaOntologyUnavailable):
        generate_proposals(databases=["db"], base_url="http://nvidia.internal", transport=transport)


def test_fetch_unavailable_on_connection_error_no_fallback() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    transport = httpx.MockTransport(handler)
    with pytest.raises(NvidiaOntologyUnavailable):
        generate_proposals(databases=["db"], base_url="http://nvidia.internal", transport=transport)


def test_fetch_requires_databases() -> None:
    with pytest.raises(NvidiaOntologyUnavailable):
        fetch_nvidia_export(databases=[], base_url="http://nvidia.internal")
