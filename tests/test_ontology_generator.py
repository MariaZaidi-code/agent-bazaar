"""Tests for NVIDIA-only ontology generation + deterministic validation/repair.

No local LLM / seed / heuristic ontology generation. Validation, canonicalization,
SHACL, duplicate handling, parent resolution, unit sanitization and merge are kept.
"""

from __future__ import annotations

import pytest

from agent_bazaar.ontology import generator
from agent_bazaar.ontology.domain import SEED_CONCEPTS, concepts_to_graph, merge_concepts
from agent_bazaar.ontology.generator import (
    ConceptProposal,
    NvidiaOntologyUnavailable,
    domain_layer_to_graph,
    drop_seed_duplicates,
    generate_domain_layer,
    proposals_to_concepts,
    resolve_parents,
    sanitize_proposals,
    uncovered_field_samples,
    validate_unit_choices,
)
from agent_bazaar.ontology.upper import upper_with_units
from agent_bazaar.ontology.validator import validate_graph


def _field(field_name: str) -> dict[str, str]:
    return {"field_name": field_name, "type": "float", "description": "", "tool_id": "t"}


def _assert_graph_conforms(concepts) -> None:
    graph = upper_with_units()
    for triple in concepts_to_graph(concepts):
        graph.add(triple)
    result = validate_graph(graph)
    assert result.conforms, result.report_text


def test_no_nvidia_source_raises_no_silent_seed_or_llm_fallback() -> None:
    with pytest.raises(NvidiaOntologyUnavailable):
        generate_domain_layer([], None)
    with pytest.raises(NvidiaOntologyUnavailable):
        generate_domain_layer([_field("zwibble_flux")], object())  # a client does NOT enable local generation
    with pytest.raises(NvidiaOntologyUnavailable):
        generate_domain_layer([_field("zwibble_flux")], use_llm=True)  # use_llm ignored; no local LLM


def test_nvidia_proposals_are_validated_merged_and_not_silently_dropped() -> None:
    layer = generate_domain_layer(
        [_field("zwibble_flux")],
        nvidia_proposals=[ConceptProposal(label="Zwibble flux", data_type="float")],
    )
    assert layer.source == "nvidia"
    assert any(c.local_name == "ZwibbleFlux" for c in layer.concepts)  # not silently dropped
    _assert_graph_conforms(layer.concepts)
    assert validate_graph(domain_layer_to_graph(layer)).conforms


def test_duplicate_nvidia_proposal_against_seed_is_dropped() -> None:
    layer = generate_domain_layer([], nvidia_proposals=[ConceptProposal(label="Temperature", data_type="float")])
    assert layer.source == "nvidia"
    assert validate_graph(domain_layer_to_graph(layer)).conforms
    assert sum(1 for c in layer.concepts if c.label.lower() == "temperature") == 1


def test_no_local_llm_repair_silent_substitution(monkeypatch, tmp_path) -> None:
    # force SHACL failure; generator must NOT call a local LLM to repair
    def always_bad(graph, *a, **k):
        from agent_bazaar.protocols import ValidationResult, Violation

        return ValidationResult(
            conforms=False, violations=[Violation(message="forced", focus_node="urn:x")], report_text=""
        )

    monkeypatch.setattr(generator, "validate_graph", always_bad)
    with pytest.raises(generator.OntologyGenerationError):
        generate_domain_layer(
            [], nvidia_proposals=[ConceptProposal(label="Zwibble", data_type="float")],
            violation_log_path=tmp_path / "v.jsonl",
        )


def test_nvidia_generate_callable_used_and_no_local_fallback() -> None:
    called = {"n": 0}

    def nvidia_generate(*, field_samples, databases, base_url, api_key):
        called["n"] += 1
        return [ConceptProposal(label="Zwibble", data_type="float")]

    layer = generate_domain_layer([], nvidia_generate=nvidia_generate, databases=["db"])
    assert called["n"] == 1
    assert layer.source == "nvidia"
    assert layer.attempts == 0 and layer.batches == 0 and layer.failed_batches == 0


def test_sanitize_invalid_unit_family() -> None:
    proposal = ConceptProposal(
        label="Temperature", data_type="float", unit_family="Fahrenheit", default_unit="Fahrenheit"
    )
    problems = validate_unit_choices([proposal])
    sanitized, sanitize_problems = sanitize_proposals([proposal])
    concepts = proposals_to_concepts(sanitized)
    assert problems and sanitize_problems
    assert sanitized[0].unit_family is None and sanitized[0].default_unit is None
    assert concepts[0].unit_bearing is False


def test_parents_are_resolved_against_the_seed() -> None:
    proposal = ConceptProposal(
        label="Air temperature reading", data_type="float", parents=["Temperature", "Date-time instant"]
    )
    resolved, problems = resolve_parents([proposal], SEED_CONCEPTS)
    concepts = proposals_to_concepts(resolved, SEED_CONCEPTS)
    assert not problems
    assert concepts[0].parents == ["Temperature", "DateTime"]


def test_unresolvable_parents_fall_back_to_concept_root() -> None:
    proposal = ConceptProposal(label="Search filter", data_type="string", parents=["Nonexistent thing"])
    resolved, problems = resolve_parents([proposal], SEED_CONCEPTS)
    concepts = proposals_to_concepts(resolved, SEED_CONCEPTS)
    assert concepts[0].parents == ["Concept"] and problems


def test_proposals_without_parents_are_reparented_to_concept() -> None:
    proposal = ConceptProposal(label="Search filter", data_type="string", parents=[])
    resolved, _ = resolve_parents([proposal], SEED_CONCEPTS)
    concepts = proposals_to_concepts(resolved, SEED_CONCEPTS)
    assert concepts[0].parents == ["Concept"]
    _assert_graph_conforms(concepts)


def test_proposals_restating_seed_concepts_are_dropped() -> None:
    proposals = [
        ConceptProposal(label="Temperature", data_type="float"),
        ConceptProposal(label="Wind speed reading", data_type="float"),
    ]
    fresh, dropped = drop_seed_duplicates(proposals, SEED_CONCEPTS)
    assert [p.label for p in fresh] == ["Wind speed reading"] and dropped == ["Temperature"]


def test_uncovered_field_heuristic_uses_seed_aliases() -> None:
    samples = [_field("temperature_2m"), _field("zwibble_flux")]
    uncovered = uncovered_field_samples(samples, SEED_CONCEPTS)
    names = [s["field_name"] for s in uncovered]
    assert "temperature_2m" not in names and "zwibble_flux" in names


def test_merge_never_leaves_duplicate_labels_or_aliases() -> None:
    proposals = [
        ConceptProposal(label="Temperature", data_type="float", unit_family="TemperatureUnit", default_unit="Celsius"),
        ConceptProposal(
            label="Air Temperature",
            data_type="float",
            aliases=["temp"],
            unit_family="TemperatureUnit",
            default_unit="Celsius",
        ),
        ConceptProposal(label="Air Temperature", data_type="float"),
    ]
    merged = merge_concepts([*SEED_CONCEPTS, *proposals_to_concepts(proposals)])
    labels = [c.label for c in merged]
    aliases = [a for c in merged for a in c.aliases]
    assert len(labels) == len(set(labels))
    assert len(aliases) == len(set(aliases))
    graph = upper_with_units()
    for triple in concepts_to_graph(merged):
        graph.add(triple)
    duplicate_messages = [i.message for i in validate_graph(graph).violations if "duplicate" in i.message.lower()]
    assert duplicate_messages == []

