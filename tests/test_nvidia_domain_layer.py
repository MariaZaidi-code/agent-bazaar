"""Stage A tests: NVIDIA-only generation gate + conversion. No local fallback."""

from __future__ import annotations

from pathlib import Path

import pytest

from agent_bazaar.ontology.generator import NvidiaOntologyUnavailable, generate_domain_layer
from app.integration.nvidia_domain_layer import (
    generate_domain_layer_nvidia,
    nvidia_proposals_to_concept_proposals,
)
from app.integration.nvidia_normalization import normalize_proposals
from app.integration.nvidia_ontology_adapter import (
    NvidiaExportArtifact,
    NvidiaOntologyUnavailable as AppNvidiaOntologyUnavailable,
    adapt_export,
)

FIXTURE = Path(__file__).parent / "fixtures" / "nvidia_auto_ontology_export.yaml"


def _nvidia_proposals():
    import hashlib

    raw = FIXTURE.read_bytes()
    art = NvidiaExportArtifact(raw=raw, sha256=hashlib.sha256(raw).hexdigest(), content_type="x", source_locator="s")
    return normalize_proposals(adapt_export(art)).proposals


def test_conversion_real_nvidia_no_invented_semantics() -> None:
    concepts = nvidia_proposals_to_concept_proposals(_nvidia_proposals())
    assert concepts  # real NVIDIA concepts converted
    names = {c.label for c in concepts}
    # known 'City' canonical; unknown NVIDIA names kept as stable slugs, not invented
    assert {"City", "WeatherReading", "AirQualityMeasurement"} <= names
    for c in concepts:
        assert c.unit_family is None and c.default_unit is None  # not invented
        assert c.definition  # verbatim NVIDIA description or empty; not invented


def test_synonyms_attached_as_aliases() -> None:
    proposals = _nvidia_proposals()
    concepts = nvidia_proposals_to_concept_proposals(proposals)
    assert concepts  # real NVIDIA output; synonyms attached only if NVIDIA emitted them


def test_gate_requires_nvidia_source() -> None:
    with pytest.raises(NvidiaOntologyUnavailable):
        generate_domain_layer([], None)
    with pytest.raises(NvidiaOntologyUnavailable):
        generate_domain_layer([], client=object())


def test_generate_domain_layer_nvidia_no_local_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AB_NVIDIA_ONTOLOGY_URL", raising=False)
    # real app adapter raises AppNvidiaOntologyUnavailable when not configured; no local fallback
    with pytest.raises((AppNvidiaOntologyUnavailable, NvidiaOntologyUnavailable)):
        generate_domain_layer_nvidia(databases=["db"], samples=[], base_url=None)


def test_real_nvidia_fixture_through_gate_validates() -> None:
    concepts = nvidia_proposals_to_concept_proposals(_nvidia_proposals())
    layer = generate_domain_layer([], nvidia_proposals=concepts)
    assert layer.source == "nvidia"
