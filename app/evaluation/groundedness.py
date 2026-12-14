"""Deterministic claim-evidence groundedness scoring (defect D-11).

The score answers one question: how much of a generated answer is supported
by the evidence the execution actually produced?

Method — transparent, no LLM, nothing invented:

* the answer is split into sentences;
* each sentence's content tokens are compared with every executed step
  output (the evidence); sentence support is the best token recall;
* every numeric literal in the answer must appear verbatim in the evidence,
  otherwise it is counted as an unsupported number;
* groundedness is the mean sentence support across token-bearing sentences.

A missing measurement returns ``score=None`` with a reason, so "not scored"
is never reported as either a perfect or a failing score.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable
from typing import Any

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has",
    "have", "in", "is", "it", "its", "of", "on", "or", "that", "the", "their",
    "there", "these", "this", "to", "was", "were", "will", "with", "we", "you",
    "your", "not", "no", "but", "if", "then", "than", "into", "over", "under",
    "per", "via", "also", "can", "may", "all", "any", "each", "such", "only",
    "more", "most", "some", "other", "which", "who", "whom", "based", "using",
}

_METHOD = (
    "token recall of each answer sentence against executed step outputs; "
    "every number in the answer must appear in the evidence"
)

_TOKEN_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9'._-]*")
# Matches a whole number / decimal literal, tolerating a trailing sentence
# period ("987654.00.") and thousands separators ("55,700.00").
_NUM_RE = re.compile(r"(?<![\w.,])\d[\d,]*(?:\.\d+)?")
_SPLIT_RE = re.compile(r"(?<=[.!?])\s+|\n+")


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in _SPLIT_RE.split(text or "") if part and part.strip()]


def _tokens(text: str) -> set[str]:
    out: set[str] = set()
    for raw in _TOKEN_RE.findall(text or ""):
        token = raw.strip("._-'").lower()
        if len(token) > 1 and token not in _STOPWORDS:
            out.add(token)
    return out


def _as_text(evidence: Any) -> str:
    if isinstance(evidence, str):
        return evidence
    try:
        return json.dumps(evidence, default=str, ensure_ascii=False)
    except (TypeError, ValueError):  # pragma: no cover - defensive
        return str(evidence)


def score_groundedness(answer: str, evidence: Iterable[Any]) -> dict[str, Any]:
    """Score how well ``answer`` is supported by ``evidence``.

    Returns a dict with ``score`` (0..1 or None), ``numeric_support``
    (0..1 or None), per-sentence detail and a ``method`` disclosure.
    """
    docs = [text for item in (evidence or []) if (text := _as_text(item)).strip()]
    docs_lower = [doc.lower() for doc in docs]
    context = " \n".join(docs_lower)
    base: dict[str, Any] = {
        "method": _METHOD,
        "evidence_chars": sum(len(doc) for doc in docs),
        "evidence_docs": len(docs),
    }

    if not (answer or "").strip():
        base.update(
            score=None, supported_rate=None, numeric_support=None,
            reason="no answer to score", sentences=[],
        )
        return base
    if not docs:
        base.update(
            score=None,
            supported_rate=None,
            numeric_support=None,
            reason="no executed evidence captured for this answer",
            sentences=[],
        )
        return base

    detail: list[dict[str, Any]] = []
    supports: list[float] = []
    for sentence in _sentences(answer):
        tokens = _tokens(sentence)
        if not tokens:
            continue
        best = 0.0
        unsupported: list[str] = []
        for doc in docs_lower:
            hits = sum(1 for token in tokens if token in doc)
            recall = hits / len(tokens)
            if recall > best:
                best = recall
                unsupported = sorted(token for token in tokens if token not in doc)
        # a sentence is grounded when its content tokens occur in evidence
        supports.append(round(best, 4))
        detail.append(
            {
                "text": sentence[:240],
                "support": round(best, 4),
                "unsupported_tokens": unsupported[:8],
            }
        )

    numbers = _NUM_RE.findall(answer)
    evidence_numbers = set()
    for doc in docs:
        for raw in _NUM_RE.findall(doc):
            try:
                evidence_numbers.add(round(float(raw.replace(",", "")), 6))
            except ValueError:
                continue
    numbers_found: list[str] = []
    for num in numbers:
        if num.lower() in context:
            numbers_found.append(num)
            continue
        # formatting-only differences (55,700.00 vs 55700.0) are the same
        # number — match numerically instead of punishing the rendering.
        try:
            value = round(float(num.replace(",", "")), 6)
        except ValueError:
            continue
        if any(abs(value - other) <= max(1e-6, abs(value) * 1e-9) for other in evidence_numbers):
            numbers_found.append(num)
    numeric_support = round(len(numbers_found) / len(numbers), 4) if numbers else None
    supported_rate = (
        round(sum(1 for value in supports if value >= 0.5) / len(supports), 4) if supports else None
    )

    base.update(
        score=round(sum(supports) / len(supports), 4) if supports else None,
        supported_rate=supported_rate,
        numeric_support=numeric_support,
        numbers_total=len(numbers),
        numbers_supported=len(numbers_found),
        unsupported_numbers=[num for num in numbers if num not in numbers_found][:8],
        sentences=detail[:12],
        reason=None,
    )
    if base["score"] is None:
        base["reason"] = "answer carried no token-bearing sentences"
    return base
