"""Phase 12 evaluation tests (no fabricated results)."""

from __future__ import annotations

from pathlib import Path

from app.eval.ontology_eval import evaluate, prf1
from app.integration.nvidia_normalization import normalize_proposals
from app.integration.nvidia_ontology_adapter import NvidiaExportArtifact, adapt_export

FIXTURE = Path(__file__).parent / "fixtures" / "nvidia_auto_ontology_export.yaml"


def test_prf1_math_and_insufficient_data() -> None:
    r = prf1({"a", "b"}, {"a", "c"})
    assert r["tp"] == 1 and r["fp"] == 1 and r["fn"] == 1
    assert r["precision"] == 0.5 and r["recall"] == 0.5 and r["f1"] == 0.5
    empty = prf1(set(), set())
    assert empty["status"] == "insufficient_data"
    assert empty["precision"] is None and empty["recall"] is None and empty["f1"] is None


def test_real_fixture_against_known_sample_ground_truth() -> None:
    import hashlib

    raw = FIXTURE.read_bytes()
    art = NvidiaExportArtifact(raw=raw, sha256=hashlib.sha256(raw).hexdigest(), content_type="x", source_locator="s")
    proposals = normalize_proposals(adapt_export(art)).proposals
    predicted = [p.payload["normalized"]["concept"] for p in proposals if p.kind.value == "concept"]
    # Ground truth = real sample DB entities; not invented numbers.
    gold = ["City", "Weather Reading", "Air Quality Measurement"]
    report = evaluate(predicted_concepts=predicted, gold_concepts=gold)
    assert report.counts["gold_concepts"] == 3
    assert report.concepts["recall"] == 1.0  # all real entities found
    assert report.concepts["tp"] == 3


def test_missing_gold_is_insufficient_not_fake_perfect() -> None:
    report = evaluate(predicted_concepts=["City"], gold_concepts=[])
    assert report.concepts["status"] == "insufficient_data"
    assert any("no gold" in n for n in report.notes)

