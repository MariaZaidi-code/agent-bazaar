"""Final-answer synthesis from real specialist outputs.

One implementation, used by both the workflow ``merge`` node (``synthesize``
mode) and the A2A coordinator ``POST /api/coordinator/run``.  It never invents
evidence: every sentence in the answer is either quoted from a specialist
output, extracted verbatim from a specialist output, or an explicit statement
about what is missing.

When a configured LLM is available the specialist outputs are sent to it and
the returned markdown is used (after a shape check).  Without an LLM — or when
the LLM call fails — the evidence composer below builds the same eight
sections from the specialist text, and the answer says so in its limitations
section.
"""

from __future__ import annotations

import re
from typing import Any

SECTION_TITLES = (
    "Executive summary",
    "Findings from uploaded documents",
    "Quantitative findings from database analysis",
    "Relevant external research",
    "Identified problems",
    "Evidence-supported recommendations",
    "Sources and citations",
    "Limitations and missing information",
)

ROLE_FOR_CAPABILITY = {
    "AnswerFromDocument": "document",
    "QueryStructuredData": "database",
    "SearchResearchPapers": "external",
    "SearchNews": "external",
    "SearchRepositories": "external",
    "SearchQuestions": "external",
}

_PROBLEM_RE = re.compile(
    r"\b(risk|risks|declin\w*|drop\w*|problem\w*|issue\w*|concern\w*|gap\w*|"
    r"shortfall\w*|loss\w*|losses|flat|underperform\w*|churn\w*|threat\w*)\b",
    re.I,
)
_RECOMMEND_RE = re.compile(
    r"\b(recommend\w*|should\w*|action\w*|mitigat\w*|improv\w*|opportunit\w*|"
    r"priority|priorities|next step\w*|focus\w*|hedg\w*|qualif\w*|cut\b|reduce\w*|"
    r"tighten\w*|increase\w*|diversif\w*|review\w*|renegotiat\w*)\b",
    re.I,
)
_URL_RE = re.compile(r"https?://[^\s)\]>,;\"']+")

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+")


def _clean(text: Any) -> str:
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    return " ".join(text.split())


def _sentences(text: str) -> list[str]:
    parts = [part.strip() for part in _SENTENCE_SPLIT.split(text or "") if part.strip()]
    return [part for part in parts if len(part) >= 25]


def _pick(text: str, pattern: re.Pattern[str], limit: int = 4) -> list[str]:
    hits: list[str] = []
    for sentence in _sentences(text):
        if not pattern.search(sentence) or sentence in hits:
            continue
        # A result listing is not a finding: skip link/URL sentences and
        # "Top N results" style enumerations.
        if _URL_RE.search(sentence) or re.match(r"^(top\s+\d+|here are|results)", sentence, re.I):
            continue
        if sentence.count(";") >= 2 and not re.search(r"\d", sentence):
            continue
        hits.append(sentence)
        if len(hits) >= limit:
            break
    return hits


def _sql_of(contribution: dict[str, Any]) -> list[str]:
    found: list[str] = []
    data = contribution.get("data")
    stack: list[Any] = [data]
    seen = 0
    while stack and seen < 200:
        seen += 1
        item = stack.pop()
        if isinstance(item, dict):
            for key, value in item.items():
                if key in {"sql", "query", "executed_sql"} and isinstance(value, str) and value.strip():
                    if value.strip() not in found:
                        found.append(value.strip())
                elif isinstance(value, (dict, list)):
                    stack.append(value)
        elif isinstance(item, list):
            stack.extend(item)
    return found[:5]


def _first_line(text: str, limit: int = 260) -> str:
    clean = _clean(text)
    if not clean:
        return ""
    sentence = _sentences(clean)
    take = sentence[0] if sentence else clean
    return take if len(take) <= limit else take[: limit - 1].rstrip() + "…"


def _contribution_label(contribution: dict[str, Any]) -> str:
    role = str(contribution.get("role") or "other")
    name = _clean(contribution.get("label") or contribution.get("agent") or contribution.get("node_id") or role)
    return f"{name} ({role})"


def build_synthesis(
    task: str,
    contributions: list[dict[str, Any]],
    *,
    llm: Any | None = None,
    missing: list[str] | None = None,
) -> dict[str, Any]:
    """Build the eight-section final answer from specialist outputs.

    ``contributions`` items support: ``role`` (document|database|external|other),
    ``agent``, ``answer``, ``status``, ``data`` (structured tool/DB output),
    ``node_id`` (workflow node id) and ``error``.
    """
    usable = [
        item
        for item in contributions
        if _clean(item.get("answer")) and str(item.get("status") or "completed") not in {"failed", "blocked"}
    ]
    failed = [
        item
        for item in contributions
        if str(item.get("status") or "") in {"failed", "blocked"} or item.get("error")
    ]
    missing_parts = [str(item) for item in (missing or [])]
    for item in failed:
        missing_parts.append(f"{_contribution_label(item)} did not complete: {_clean(item.get('error'))[:200]}")

    llm_answer = ""
    llm_error = ""
    if llm is not None and getattr(llm, "enabled", False) and usable:
        llm_answer, llm_error = _llm_synthesis(task, usable, llm)
    if llm_answer:
        sections = _split_sections(llm_answer)
        return {
            "answer": llm_answer,
            "sections": sections,
            "mode": "llm",
            "sources": _sources(usable),
            "limitations": missing_parts,
            "llm_error": llm_error,
        }

    sections = _compose_sections(task, usable, missing_parts)
    answer = "\n\n".join(f"**{title}**\n{body}" for title, body in sections)
    return {
        "answer": answer,
        "sections": [{"title": title, "body": body} for title, body in sections],
        "mode": "evidence-composer",
        "sources": _sources(usable),
        "limitations": missing_parts,
        "llm_error": llm_error,
    }


def _llm_synthesis(task: str, usable: list[dict[str, Any]], llm: Any) -> tuple[str, str]:
    import asyncio

    blocks = []
    for item in usable:
        blocks.append(
            f"### {_contribution_label(item)}\n"
            f"status: {item.get('status') or 'completed'}\n"
            f"{_clean(item.get('answer'))[:2500]}"
        )
    system = (
        "You are a thorough analyst. Use ONLY the specialist outputs given. Never invent numbers, "
        "links, sources or facts. If a section has no evidence, say that clearly. "
        "Write a complete, useful final answer: report the concrete research findings; for every "
        "repository describe its name, stars, language and what it provides; compare the results "
        "when several are given and state which fits the request best and why; include the "
        "relevant source links exactly as returned by the specialists; and state the limitations "
        "and missing information. Reply in markdown with exactly these headings:\n"
        + "\n".join(f"## {title}" for title in SECTION_TITLES)
    )
    prompt = f"User request: {task}\n\nSpecialist outputs:\n\n" + "\n\n".join(blocks)
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        result = asyncio.run(llm.complete(prompt, system=system, max_tokens=1600))
    else:
        # An event loop is already running (async caller): use a fresh one in a thread.
        # Check the loop first so no coroutine is created and leaked unawaited.
        import concurrent.futures

        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            result = pool.submit(asyncio.run, llm.complete(prompt, system=system, max_tokens=1600)).result(timeout=120)
    if getattr(result, "error", None):
        return "", str(result.error)
    text = _clean(getattr(result, "text", ""))
    if len(text) < 200 or "## " not in text:
        return "", "LLM returned an unusable synthesis"
    return text, ""


def _split_sections(answer: str) -> list[dict[str, str]]:
    parts = re.split(r"^##\s+", answer, flags=re.M)
    sections: list[dict[str, str]] = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        lines = part.splitlines()
        title = lines[0].strip("# ").strip()
        body = "\n".join(lines[1:]).strip()
        sections.append({"title": title, "body": body})
    return sections


def _role_items(usable: list[dict[str, Any]], role: str) -> list[dict[str, Any]]:
    return [item for item in usable if str(item.get("role") or "other") == role]


def _answers(items: list[dict[str, Any]]) -> str:
    return "\n\n".join(
        f"[{_contribution_label(item)}] {_clean(item.get('answer'))}" for item in items
    )


def _sources(usable: list[dict[str, Any]]) -> list[str]:
    sources: list[str] = []
    for item in usable:
        for url in _URL_RE.findall(_clean(item.get("answer"))):
            if url not in sources:
                sources.append(url)
        for sql in _sql_of(item):
            entry = f"SQL executed by {_contribution_label(item)}: {sql}"
            if entry not in sources:
                sources.append(entry)
        names = (item.get("data") or {}).get("document_names") if isinstance(item.get("data"), dict) else None
        for name in names or []:
            entry = f"Uploaded document: {name}"
            if entry not in sources:
                sources.append(entry)
    return sources[:40]


def _compose_sections(
    task: str, usable: list[dict[str, Any]], missing: list[str]
) -> list[tuple[str, str]]:
    docs = _role_items(usable, "document")
    data = _role_items(usable, "database")
    external = _role_items(usable, "external")

    summary_lines = []
    for role_name, items in (("documents", docs), ("database", data), ("external research", external)):
        if not items:
            continue
        summary_lines.append(
            f"- {role_name}: " + " / ".join(_first_line(item.get("answer", "")) for item in items[:2])
        )
    executive = (
        f"Question: {_clean(task)}\n"
        + ("Findings from the specialists:\n" + "\n".join(summary_lines) if summary_lines else "")
        + ("" if summary_lines else "No specialist produced a usable finding.")
    )

    def block(items: list[dict[str, Any]], empty: str) -> str:
        if not items:
            return empty
        return "\n\n".join(
            f"[{_contribution_label(item)}]\n{_clean(item.get('answer'))[:2200]}" for item in items
        )

    problems: list[str] = []
    recommendations: list[str] = []
    for item in usable:
        label = _contribution_label(item)
        answer = _clean(item.get("answer"))
        for sentence in _pick(answer, _PROBLEM_RE, limit=3):
            entry = f"- {sentence} — source: {label}"
            if entry not in problems:
                problems.append(entry)
        for sentence in _pick(answer, _RECOMMEND_RE, limit=3):
            if _PROBLEM_RE.search(sentence) and not _RECOMMEND_RE.search(sentence):
                continue
            entry = f"- {sentence} — source: {label}"
            if entry not in recommendations:
                recommendations.append(entry)

    sources = _sources(usable)
    limitations = list(dict.fromkeys(missing))
    if not docs:
        limitations.append("No uploaded-document evidence was available for this run.")
    if not data:
        limitations.append("No database analysis was available for this run.")
    if not external:
        limitations.append("No external research was available for this run.")
    limitations.append(
        "This summary is assembled from the specialist text because no LLM provider is configured; "
        "nothing was added beyond their statements."
    )

    return [
        ("Executive summary", executive),
        (
            "Findings from uploaded documents",
            block(docs, "No document specialist ran, or it returned no usable evidence."),
        ),
        (
            "Quantitative findings from database analysis",
            block(data, "No database specialist ran, or it returned no usable rows."),
        ),
        (
            "Relevant external research",
            block(external, "No external research was retrieved for this question."),
        ),
        (
            "Identified problems",
            "\n".join(problems)
            if problems
            else "The specialist outputs do not state a problem in explicit terms.",
        ),
        (
            "Evidence-supported recommendations",
            "\n".join(recommendations)
            if recommendations
            else "The specialist outputs contain no recommendation. The problems above need review.",
        ),
        (
            "Sources and citations",
            "\n".join(f"- {source}" for source in sources)
            if sources
            else "No source references were returned by the specialists.",
        ),
        ("Limitations and missing information", "\n".join(f"- {item}" for item in limitations)),
    ]


def contributions_from_handoffs(handoffs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Map coordinator handoff records to synthesis contributions."""
    contributions: list[dict[str, Any]] = []
    for handoff in handoffs:
        capability = str(handoff.get("capability") or "")
        role = ROLE_FOR_CAPABILITY.get(capability, "other")
        item: dict[str, Any] = {
            "role": role,
            "agent": str(handoff.get("member_name") or handoff.get("recipient") or capability),
            "answer": str(handoff.get("answer") or ""),
            "status": "failed" if handoff.get("kind") == "error" else str(handoff.get("status") or "completed"),
            "error": str(handoff.get("error") or ""),
        }
        contributions.append(item)
    return contributions
