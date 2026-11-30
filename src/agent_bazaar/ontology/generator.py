"""NVIDIA-only ontology generation + deterministic validation/repair.

NVIDIA Auto Ontology is the **mandatory sole** ontology generation/enrichment
engine. This module no longer generates ontology knowledge itself and contains
no local LLM or heuristic ontology generator. It provides a **NVIDIA-only gate**
(`generate_domain_layer`) that accepts NVIDIA-derived `ConceptProposal`s (from
`app.integration.nvidia_ontology_adapter` + `app.integration.nvidia_normalization`,
injected by the caller because this package must not import `app`), validates
and repairs them against SHACL + duplicate rules + canonical vocabulary, and
merges approved results. All previously **validation/repair** helpers are kept.

No silent local/seed/LLM/heuristic substitution. If no NVIDIA source is
provided, `NvidiaOntologyUnavailable` is raised. Existing approved ontology
data (seed + committed RDF + `app/data/ontology.json` + PlatformStore
corrections) remains readable and is NOT regenerated. `client`/`use_llm` are
accepted for backward compatibility but are **ignored**; no local LLM is called.

`NvidiaOntologyUnavailable` here mirrors the app adapter's error; callers may
catch either. SHACL remains authoritative; violations raise
`OntologyGenerationError`.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from rdflib import Graph

from agent_bazaar.config import Settings, get_settings
from agent_bazaar.ontology.domain import (
    SEED_CONCEPTS,
    DomainConcept,
    concepts_to_graph,
    merge_concepts,
)
from agent_bazaar.ontology.ns import AB
from agent_bazaar.ontology.units import UNIT_FAMILIES, unit_def
from agent_bazaar.ontology.upper import upper_with_units
from agent_bazaar.ontology.validator import log_violations, validate_graph
from agent_bazaar.protocols import ValidationResult, Violation

logger = logging.getLogger(__name__)

DATA_TYPES = ("float", "integer", "string", "boolean", "date", "datetime", "object", "array")
UPPER_PROPERTIES = (
    "hasCapability", "hasInput", "hasOutput", "makesClaim", "supportedBy", "providedBy",
    "hasTrust", "mapsTo", "fieldPath", "direction", "confidence", "unit", "unitOfFamily",
    "hasDataType", "unitBearing", "unitFamily", "defaultUnit", "label", "altLabel",
)
STOPWORDS = frozenset({"the", "of", "a", "an", "for", "is", "id"})


class ConceptProposal(BaseModel):
    label: str
    data_type: Literal["float", "integer", "string", "boolean", "date", "datetime", "object", "array"]
    parents: list[str] = Field(default_factory=lambda: ["Concept"])
    unit_family: str | None = None
    default_unit: str | None = None
    aliases: list[str] = Field(default_factory=list)
    definition: str = ""


class ProposalBatch(BaseModel):
    model_config = ConfigDict(extra="allow")

    concepts: list[ConceptProposal] = Field(default_factory=list)


class DomainLayer(BaseModel):
    concepts: list[DomainConcept]
    source: Literal["seed", "llm", "mixed", "nvidia"]
    violations_found: int
    violations_fixed: int
    attempts: int
    uncovered_fields: list[str]
    batches: int
    failed_batches: int = 0


class OntologyGenerationError(Exception):
    def __init__(self, violations: list[Violation]):
        self.violations = list(violations)
        super().__init__(
            f"ontology generation failed SHACL validation with {len(self.violations)} violation(s)"
        )


class NvidiaOntologyUnavailable(OntologyGenerationError):
    """NVIDIA Auto Ontology is unavailable, not configured, or returned an error.

    No local/seed/LLM/heuristic ontology generation is performed. Existing
    approved ontology data remains readable; only *new* generation fails.
    """

    def __init__(self, message: str) -> None:
        Exception.__init__(self, message)
        self.violations = []


# ---------------------------------------------------------------------------
# Validation / repair helpers (kept; no LLM, no silent generation)
# ---------------------------------------------------------------------------


def validate_unit_choices(proposals: list[ConceptProposal]) -> list[str]:
    problems: list[str] = []
    for proposal in proposals:
        family = proposal.unit_family
        if family is not None and family not in UNIT_FAMILIES:
            problems.append(
                f"{proposal.label!r}: unknown unit family {family!r}; expected one of {sorted(UNIT_FAMILIES)}"
            )
            continue
        if proposal.default_unit is None:
            continue
        unit_name = proposal.default_unit.rsplit("#", 1)[-1]
        definition = unit_def(unit_name)
        if definition is None:
            problems.append(f"{proposal.label!r}: unknown default unit {unit_name!r}")
        elif family is None:
            problems.append(f"{proposal.label!r}: default unit {unit_name!r} has no unit family")
        elif definition.family != family:
            problems.append(
                f"{proposal.label!r}: default unit {unit_name!r} belongs to {definition.family!r}, not {family!r}"
            )
    return problems


def sanitize_proposals(proposals: list[ConceptProposal]) -> tuple[list[ConceptProposal], list[str]]:
    problems = validate_unit_choices(proposals)
    sanitized: list[ConceptProposal] = []
    for proposal in proposals:
        changes: dict[str, Any] = {}
        family = proposal.unit_family
        if family is not None and family not in UNIT_FAMILIES:
            changes["unit_family"] = None
            if proposal.default_unit is not None:
                changes["default_unit"] = None
        elif proposal.default_unit is not None:
            unit_name = proposal.default_unit.rsplit("#", 1)[-1]
            definition = unit_def(unit_name)
            if definition is None or family is None or definition.family != family:
                changes["default_unit"] = None
            else:
                changes["default_unit"] = unit_name
        sanitized.append(proposal.model_copy(update=changes) if changes else proposal)
    return sanitized, problems


def _pascal_case(label: str) -> str:
    words = re.findall(r"[A-Za-z0-9]+", label)
    name = "".join(word[:1].upper() + word[1:] for word in words)
    return name or "Concept"


def parent_index(concepts: Sequence[DomainConcept]) -> dict[str, str]:
    index: dict[str, str] = {"concept": "Concept"}
    for concept in concepts:
        index.setdefault(concept.local_name.lower(), concept.local_name)
        index.setdefault(concept.label.lower(), concept.local_name)
        for alias in concept.aliases:
            index.setdefault(alias.lower(), concept.local_name)
    return index


def resolve_parents(
    proposals: list[ConceptProposal], known: Sequence[DomainConcept] = ()
) -> tuple[list[ConceptProposal], list[str]]:
    """Map proposed parents onto canonical local names; drop unresolvable -> Concept."""
    index = parent_index(known)
    batch: dict[str, str] = {}
    for proposal in proposals:
        label = proposal.label.strip().lower()
        if label:
            batch.setdefault(label, _pascal_case(proposal.label))
    resolved: list[ConceptProposal] = []
    problems: list[str] = []
    for proposal in proposals:
        parents: list[str] = []
        dropped: list[str] = []
        for raw in proposal.parents:
            candidate = str(raw).strip()
            if not candidate:
                continue
            local = candidate.rsplit("#", 1)[-1]
            match = (
                index.get(local.lower())
                or index.get(candidate.lower())
                or batch.get(local.lower())
                or batch.get(candidate.lower())
            )
            if match and match not in parents:
                parents.append(match)
            elif match is None:
                dropped.append(candidate)
        if not parents:
            parents = ["Concept"]
            if dropped:
                problems.append(
                    f"{proposal.label!r}: unresolvable parent(s) {sorted(dropped)}; re-parented to 'Concept'"
                )
        resolved.append(proposal.model_copy(update={"parents": parents}))
    return resolved, problems


def drop_seed_duplicates(
    proposals: list[ConceptProposal], known: Sequence[DomainConcept]
) -> tuple[list[ConceptProposal], list[str]]:
    index = parent_index(known)
    kept: list[ConceptProposal] = []
    dropped: list[str] = []
    for proposal in proposals:
        label = proposal.label.strip().lower()
        local = _pascal_case(proposal.label).lower()
        aliases = {alias.strip().lower() for alias in proposal.aliases if alias.strip()}
        if label in index or local in index or aliases & set(index):
            dropped.append(proposal.label)
            continue
        kept.append(proposal)
    return kept, dropped


def proposals_to_concepts(
    proposals: list[ConceptProposal], known: Sequence[DomainConcept] = ()
) -> list[DomainConcept]:
    concepts: list[DomainConcept] = []
    used: set[str] = set()
    resolved, _ = resolve_parents(proposals, known)
    for proposal in resolved:
        base = _pascal_case(proposal.label)
        local_name = base
        counter = 2
        while local_name.lower() in used:
            local_name = f"{base}{counter}"
            counter += 1
        used.add(local_name.lower())
        concepts.append(
            DomainConcept(
                local_name=local_name, label=proposal.label, data_type=proposal.data_type,
                parents=list(proposal.parents), unit_family=proposal.unit_family,
                default_unit=proposal.default_unit, aliases=list(proposal.aliases),
                definition=proposal.definition, unit_bearing=proposal.unit_family is not None,
            )
        )
    return concepts


def _tokens(text: str) -> set[str]:
    return {t for t in re.split(r"[^a-z0-9]+", text.lower()) if len(t) >= 3 and t not in STOPWORDS}


def _concept_tokens(concepts: list[DomainConcept]) -> set[str]:
    vocabulary: set[str] = set()
    for concept in concepts:
        vocabulary |= _tokens(concept.label)
        for alias in concept.aliases:
            vocabulary |= _tokens(alias)
    return vocabulary


def uncovered_field_samples(field_samples: list[dict[str, Any]], concepts: list[DomainConcept]) -> list[dict[str, Any]]:
    vocabulary = _concept_tokens(concepts)
    uncovered: list[dict[str, Any]] = []
    for field in field_samples:
        field_tokens = _tokens(str(field.get("field_name", "")))
        if not (field_tokens & vocabulary):
            uncovered.append(field)
    return uncovered


def _prepared_seed() -> list[DomainConcept]:
    protected = {k for c in SEED_CONCEPTS for k in (c.local_name.lower(), c.label.lower())}
    claimed_aliases: set[str] = set()
    prepared: list[DomainConcept] = []
    for concept in SEED_CONCEPTS:
        own = {concept.local_name.lower(), concept.label.lower()}
        aliases: list[str] = []
        for alias in concept.aliases:
            key = alias.lower()
            if key in protected and key not in own:
                continue
            if key in claimed_aliases:
                continue
            aliases.append(alias)
            claimed_aliases.add(key)
        prepared.append(concept.model_copy(update={"aliases": aliases}))
    return prepared


def _duplicate_label_violations(existing: list[DomainConcept], proposed: list[DomainConcept]) -> list[Violation]:
    claimed: dict[str, str] = {}
    for concept in existing:
        claimed[concept.label.lower()] = concept.local_name
        claimed[concept.local_name.lower()] = concept.local_name
    violations: list[Violation] = []
    for concept in proposed:
        keys = (concept.label.lower(), concept.local_name.lower())
        owner = next((claimed[key] for key in keys if key in claimed), None)
        if owner is not None:
            violations.append(
                Violation(
                    message=f"No duplicate concepts: label {concept.label!r} collides with existing concept {owner!r}.",
                    focus_node=concept.iri(), value=concept.label,
                )
            )
        for key in keys:
            claimed.setdefault(key, concept.local_name)
    return violations


def _validate_proposed(
    seed: list[DomainConcept], proposed: list[DomainConcept], *, detect_duplicates: bool = False
) -> tuple[list[DomainConcept], ValidationResult]:
    merged = merge_concepts([*seed, *proposed])
    graph = upper_with_units()
    for triple in concepts_to_graph(merged):
        graph.add(triple)
    result = validate_graph(graph)
    duplicates = _duplicate_label_violations(seed, proposed) if detect_duplicates else []
    violations = [*result.violations, *duplicates]
    return merged, ValidationResult(
        conforms=result.conforms and not duplicates, violations=violations, report_text=result.report_text
    )


def _log_round(log_path: str | Path, round_number: int, violations: list[Violation], phase: str) -> None:
    for violation in violations:
        log_violations(log_path, {
            "round": round_number, "message": violation.message,
            "focus_node": violation.focus_node, "value": violation.value, "phase": phase,
        })


def _uncovered_names(field_samples: list[dict[str, Any]], concepts: list[DomainConcept]) -> list[str]:
    return [str(f.get("field_name", "")) for f in uncovered_field_samples(field_samples, concepts)]


# ---------------------------------------------------------------------------
# NVIDIA-only generation gate
# ---------------------------------------------------------------------------


def generate_domain_layer(
    field_samples: list[dict[str, Any]],
    client: Any | None = None,
    *,
    nvidia_proposals: list[ConceptProposal] | None = None,
    nvidia_generate: Any | None = None,
    databases: list[str] | None = None,
    base_url: str | None = None,
    api_key: str | None = None,
    settings: Settings | None = None,
    batch_size: int = 40,
    max_repair_rounds: int = 2,
    use_llm: bool | None = None,
    violation_log_path: str | Path | None = None,
) -> DomainLayer:
    """NVIDIA-only ontology generation gate + SHACL validation/repair.

    All NEW ontology concepts come from NVIDIA Auto Ontology. This function does
    NOT generate ontology itself; it validates + repairs NVIDIA proposals.

    Provide EITHER `nvidia_proposals` (already converted `ConceptProposal`s
    from the NVIDIA adapter) OR `nvidia_generate` (a callable invoked as
    ``nvidia_generate(field_samples=..., databases=..., base_url=...,
    api_key=...) -> list[ConceptProposal]``). Without a NVIDIA source,
    `NvidiaOntologyUnavailable` is raised. No local LLM/seed/heuristic fallback.

    `client`, `use_llm`, `batch_size`, `max_repair_rounds` are accepted for
    backward compatibility but are IGNORED; no local LLM is called. SHACL is
    authoritative; on violation `OntologyGenerationError` is raised. Approved
    seed concepts are merged but NOT treated as newly generated knowledge.
    """
    resolved_settings = settings or get_settings()
    log_path = (
        Path(violation_log_path) if violation_log_path is not None
        else resolved_settings.paths.out_dir / "logs" / "ontology_violations.jsonl"
    )
    seed = _prepared_seed()

    if nvidia_proposals is not None:
        proposals = list(nvidia_proposals)
    elif nvidia_generate is not None:
        produced = nvidia_generate(
            field_samples=field_samples, databases=databases, base_url=base_url, api_key=api_key
        )
        proposals = list(produced or [])
    else:
        raise NvidiaOntologyUnavailable(
            "local ontology generation is disabled; NVIDIA Auto Ontology is mandatory. "
            "Provide nvidia_proposals or nvidia_generate; set AB_NVIDIA_ONTOLOGY_URL "
            "and use app.integration.nvidia_domain_layer.generate_domain_layer_nvidia. "
            "No silent local/seed/LLM/heuristic fallback."
        )

    # Deterministic validation + bounded local repair of NVIDIA output (not generation).
    sanitized, unit_problems = sanitize_proposals(list(proposals))
    if unit_problems:
        logger.warning("dropped invalid NVIDIA unit choices: %s", "; ".join(unit_problems))
    fresh, duplicates = drop_seed_duplicates(sanitized, seed)
    if duplicates:
        logger.info("dropped NVIDIA proposals restating seed concepts: %s", "; ".join(duplicates))
    resolved, parent_problems = resolve_parents(fresh, seed)
    if parent_problems:
        logger.warning("resolved NVIDIA proposal parents against canonical ontology: %s", "; ".join(parent_problems))
    proposed = proposals_to_concepts(resolved, seed)

    _, validation = _validate_proposed(seed, proposed, detect_duplicates=True)
    _log_round(log_path, 0, validation.violations, "validate")
    violations_found = len(validation.violations)
    if not validation.conforms:
        raise OntologyGenerationError(validation.violations)

    merged = merge_concepts([*seed, *proposed])
    return DomainLayer(
        concepts=sorted(merged, key=lambda c: c.local_name),
        source="nvidia",
        violations_found=violations_found,
        violations_fixed=0,
        attempts=0,
        uncovered_fields=_uncovered_names(field_samples, merged),
        batches=0,
        failed_batches=0,
    )


def domain_layer_to_graph(layer: DomainLayer, include_upper: bool = True) -> Graph:
    if include_upper:
        graph = upper_with_units()
    else:
        graph = Graph()
        graph.bind("ab", AB)
    for triple in concepts_to_graph(layer.concepts):
        graph.add(triple)
    return graph


def save_domain_layer(layer: DomainLayer, path: str | Path) -> Path:
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    graph = concepts_to_graph(layer.concepts)
    graph.serialize(destination=destination, format="turtle")
    return destination

