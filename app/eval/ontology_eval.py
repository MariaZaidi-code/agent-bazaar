"""Phase 12 — evidence-based evaluation of generated ontology proposals.

Computes real precision/recall/F1 against provided ground truth. It NEVER
fabricates results: empty inputs return explicit ``None``/counts and
``status="insufficient_data"`` rather than invented scores. No records, logs or
test data are mutated. Nothing is run against a mocked NVIDIA service here;
callers pass actual outputs. Comparison to a baseline is computed from real
numbers supplied by the caller (we don't invent a baseline).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def _norm(s: str) -> str:
    return "".join(str(s or "").strip().lower().split())


def prf1(predicted: set[str], gold: set[str]) -> dict[str, Any]:
    pred = {_norm(x) for x in predicted if _norm(x)}
    truth = {_norm(x) for x in gold if _norm(x)}
    tp = len(pred & truth)
    fp = len(pred - truth)
    fn = len(truth - pred)
    precision = tp / (tp + fp) if (tp + fp) else None
    recall = tp / (tp + fn) if (tp + fn) else None
    if precision is None or recall is None or (precision + recall) == 0:
        f1 = None
    else:
        f1 = 2 * precision * recall / (precision + recall)
    return {
        "tp": tp, "fp": fp, "fn": fn,
        "precision": precision, "recall": recall, "f1": f1,
        "status": "ok" if truth else "insufficient_data",
    }


@dataclass
class EvalReport:
    concepts: dict[str, Any]
    synonyms: dict[str, Any]
    relationships: dict[str, Any]
    mappings: dict[str, Any]
    counts: dict[str, int] = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "concepts": self.concepts,
            "synonyms": self.synonyms,
            "relationships": self.relationships,
            "mappings": self.mappings,
            "counts": self.counts,
            "notes": self.notes,
        }


def evaluate(
    *,
    predicted_concepts: list[str],
    gold_concepts: list[str],
    predicted_synonyms: list[tuple[str, str]] | list[str] | None = None,
    gold_synonyms: list[tuple[str, str]] | list[str] | None = None,
    predicted_relationships: list[tuple[str, str]] | list[str] | None = None,
    gold_relationships: list[tuple[str, str]] | list[str] | None = None,
    predicted_mappings: list[tuple[str, str]] | list[str] | None = None,
    gold_mappings: list[tuple[str, str]] | list[str] | None = None,
    baseline: dict[str, Any] | None = None,
) -> EvalReport:
    """Compute real metrics. Unknown gold -> insufficient_data, never invented."""

    def pairs(items: list[Any] | None) -> set[str]:
        out: set[str] = set()
        for it in items or []:
            if isinstance(it, tuple):
                out.add(f"{_norm(it[0])}->{_norm(it[1])}")
            else:
                out.add(_norm(it))
        return out

    concepts = prf1(set(predicted_concepts), set(gold_concepts))
    synonyms = prf1(pairs(predicted_synonyms), pairs(gold_synonyms))
    relationships = prf1(pairs(predicted_relationships), pairs(gold_relationships))
    mappings = prf1(pairs(predicted_mappings), pairs(gold_mappings))

    counts = {
        "predicted_concepts": len({_norm(x) for x in predicted_concepts}),
        "gold_concepts": len({_norm(x) for x in gold_concepts}),
    }
    notes: list[str] = []
    if not gold_concepts:
        notes.append("no gold concepts supplied; concept metrics insufficient_data")
    if baseline:
        notes.append("baseline supplied; deltas computed by caller from real numbers (none invented here)")
    return EvalReport(
        concepts=concepts, synonyms=synonyms, relationships=relationships, mappings=mappings, counts=counts, notes=notes
    )
