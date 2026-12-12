"""Build the domain ontology artifact from a **NVIDIA Auto Ontology** source.

NVIDIA Auto Ontology v1.3.0 is the mandatory sole ontology generation/enrichment
engine. This script no longer uses a local LLM, `--offline`, or a curated-seed
fallback for *new* generation. It fetches NVIDIA's generated ontology (via the
read-only adapter), normalizes it, validates + repairs it against SHACL +
duplicate rules + canonical vocabulary, then writes the validated artifact.

Requirements:
  * `AB_NVIDIA_ONTOLOGY_URL` (or `--nvidia-url`) pointing at the isolated NVIDIA service.
  * `--databases` listing NVIDIA database id(s) to export (`POST /api/model/export`).
  * `AB_NVIDIA_ONTOLOGY_API_KEY` optional Bearer (env; never logged).
NVIDIA unavailable -> `NvidiaOntologyUnavailable`; no silent local/seed substitution.

Existing approved ontology remains readable; this only builds a *candidate*
artifact. Concept-level KG promotion is the separate governed pipeline
(Stage B), not this script.
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

import _bootstrap  # noqa: F401

from agent_bazaar.config import Settings, ensure_directories
from agent_bazaar.ingestion.models import flatten_fields
from agent_bazaar.ingestion.utility import IngestionUtility
from agent_bazaar.ontology.domain import concepts_to_graph, save_concepts
from agent_bazaar.ontology.units import units_graph
from agent_bazaar.ontology.upper import load_upper
from agent_bazaar.ontology.validator import validate_graph
from app.integration.nvidia_domain_layer import generate_domain_layer_nvidia

DEFAULT_NVIDIA_URL_ENV = "AB_NVIDIA_ONTOLOGY_URL"
DEFAULT_NVIDIA_KEY_ENV = "AB_NVIDIA_ONTOLOGY_API_KEY"


def field_inventory(specs_dir: Path, limit: int, settings: Settings) -> tuple[list[dict], dict]:
    utility = IngestionUtility(settings.ingestion)
    samples: list[dict] = []
    stats = {"specs": 0, "errors": 0, "fields": 0}
    files = sorted(p for p in specs_dir.glob("*.json") if p.name != "manifest.json")
    if limit:
        files = files[:limit]
    for path in files:
        try:
            spec = utility.ingest(path)
        except Exception:
            stats["errors"] += 1
            continue
        stats["specs"] += 1
        for field in flatten_fields(spec):
            samples.append(
                {
                    "field_name": field.path.rsplit(".", 1)[-1],
                    "type": field.type,
                    "description": field.description,
                    "tool_id": spec.tool_id,
                }
            )
    stats["fields"] = len(samples)
    return samples, stats


def main() -> int:
    settings = ensure_directories()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--specs", type=Path, default=settings.paths.specs_dir)
    parser.add_argument("--out", type=Path, default=settings.paths.ontology_path)
    parser.add_argument("--batch-size", type=int, default=40, help="(kept; not used for local generation)")
    parser.add_argument("--limit-specs", type=int, default=0)
    parser.add_argument("--databases", nargs="+", default=[], help="NVIDIA database id(s) to export")
    parser.add_argument("--nvidia-url", default=None, help=f"NVIDIA service base URL (or ${DEFAULT_NVIDIA_URL_ENV})")
    args = parser.parse_args()

    nvidia_url = (args.nvidia_url or os.environ.get(DEFAULT_NVIDIA_URL_ENV, "")).strip().rstrip("/")
    if not nvidia_url:
        print(
            f"error: NVIDIA Auto Ontology is mandatory; set ${DEFAULT_NVIDIA_URL_ENV} or pass --nvidia-url. "
            "No local/seed fallback."
        )
        return 2
    databases = list(args.databases)
    if not databases:
        print("error: NVIDIA is mandatory; pass --databases <nvidia-database-id> [...] to export. No local generation.")
        return 2

    samples, stats = field_inventory(args.specs, args.limit_specs, settings)
    print(f"inventory: {stats['specs']} specs, {stats['fields']} fields, {stats['errors']} unreadable")
    if not samples:
        print(f"no specs found in {args.specs}; run scripts/fetch_specs.py first")
        return 1

    log_dir = settings.paths.out_dir / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_path = log_dir / "ontology_violations.jsonl"

    # NVIDIA-only generation + SHACL validation/repair. No local LLM/seed fallback.
    layer = generate_domain_layer_nvidia(
        databases=databases,
        samples=samples,
        settings=settings,
        base_url=nvidia_url,
        api_key=os.environ.get(DEFAULT_NVIDIA_KEY_ENV) or None,
        violation_log_path=str(log_path),
    )

    ontology = load_upper()
    for triple in units_graph():
        ontology.add(triple)
    for triple in concepts_to_graph(layer.concepts):
        ontology.add(triple)
    result = validate_graph(ontology)
    if not result.conforms:
        print(f"ontology still invalid: {len(result.violations)} violations (see {log_path})")
        return 1

    args.out.parent.mkdir(parents=True, exist_ok=True)
    ontology.serialize(destination=args.out, format="turtle")
    save_concepts(layer.concepts, args.out.parent / "domain.ttl")
    summary = {
        "source": layer.source,
        "concepts": len(layer.concepts),
        "uncovered_fields": len(layer.uncovered_fields),
        "violations_found": layer.violations_found,
        "violations_fixed": layer.violations_fixed,
        "repair_rounds": layer.attempts,
        "llm_batches": layer.batches,
        "failed_batches": getattr(layer, "failed_batches", 0),
        "specs": stats,
        "ontology_path": str(args.out),
        "nvidia_source": "nvidia-auto-ontology v1.3.0 (mandatory; no local fallback)",
    }
    summary_path = log_dir / "ontology_build.json"
    summary_path.write_text(json.dumps(summary, indent=1), encoding="utf-8")

    print("\n| item | value |")
    print("| --- | --- |")
    for key in (
        "source", "concepts", "uncovered_fields", "violations_found", "violations_fixed", "repair_rounds", "llm_batches"
    ):
        print(f"| {key} | {summary[key]} |")
    print(f"\nontology written to {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())


