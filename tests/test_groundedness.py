"""Groundedness scoring (D-11) — real claim-evidence checks, no LLM."""

from __future__ import annotations

from app.evaluation.groundedness import score_groundedness


EVIDENCE = [
    '{"location": "Lahore", "temp_max": 31, "temp_min": 22, "unit": "C"}',
    '{"papers": [{"title": "Graph retrieval for agents"}]}',
]


def test_fully_supported_answer_scores_high() -> None:
    answer = "Lahore will reach 31 C and drop to 22 C. Graph retrieval for agents is listed first."
    result = score_groundedness(answer, EVIDENCE)
    assert result["score"] is not None
    # token recall against executed evidence: connective verbs ("reach",
    # "listed") are not in the tool output, so a grounded answer lands
    # well above half but below a perfect 1.0.
    assert 0.5 <= result["score"] < 1.0
    assert result["supported_rate"] == 1.0
    assert result["numeric_support"] == 1.0
    assert result["unsupported_numbers"] == []
    assert "token recall" in result["method"]


def test_numbers_missing_from_evidence_are_flagged() -> None:
    answer = "Lahore will reach 99 C tomorrow and 400 mm of rain."
    result = score_groundedness(answer, EVIDENCE)
    assert result["numeric_support"] is not None
    assert result["numeric_support"] < 1.0
    assert "99" in result["unsupported_numbers"]
    assert result["numbers_total"] == 2


def test_unsupported_sentence_lowers_the_score() -> None:
    grounded = score_groundedness("Lahore will reach 31 C.", EVIDENCE)
    invented = score_groundedness(
        "Lahore will reach 31 C. Purple zebras filed a tax return on the moon.", EVIDENCE
    )
    assert grounded["score"] is not None and invented["score"] is not None
    assert invented["score"] < grounded["score"]


def test_no_evidence_is_not_scored_rather_than_zero() -> None:
    result = score_groundedness("Any answer at all.", [])
    assert result["score"] is None
    assert result["numeric_support"] is None
    assert "no executed evidence" in (result["reason"] or "")


def test_no_answer_is_not_scored() -> None:
    result = score_groundedness("   ", EVIDENCE)
    assert result["score"] is None
    assert "no answer" in (result["reason"] or "")


def test_sentence_detail_exposes_unsupported_tokens() -> None:
    result = score_groundedness("Lahore will reach 31 C.", EVIDENCE)
    assert result["sentences"], "per-sentence detail should be reported"
    first = result["sentences"][0]
    assert first["support"] >= 0.5
    assert isinstance(first["unsupported_tokens"], list)


def test_formatting_only_number_differences_are_not_penalised() -> None:
    answer = "The refund total is 55,700.00 and the rate is 200.00."
    evidence = ['{"total": 55700.0, "rate": 200.0}']
    result = score_groundedness(answer, evidence)
    assert result["numeric_support"] == 1.0
    assert result["unsupported_numbers"] == []


def test_truly_absent_numbers_still_fail_the_numeric_check() -> None:
    result = score_groundedness("The total is 987654.00.", ['{"total": 55700.0}'])
    assert result["numeric_support"] == 0.0
    assert "987654.00" in result["unsupported_numbers"]


def test_dict_evidence_is_accepted_without_pre_serialisation() -> None:
    result = score_groundedness(
        "Lahore will reach 31 C.",
        [{"location": "Lahore", "temp_max": 31}],
    )
    assert result["score"] is not None and 0.5 <= result["score"] < 1.0
    assert result["supported_rate"] == 1.0
    assert result["evidence_docs"] == 1
