"""Presentation and reuse helpers built from real persisted task results.

Nothing here invents evidence. Every fact, source and confidence value is
computed from the stored plan steps, step outputs, answer text and trace of a
real execution.
"""

from __future__ import annotations

import re
from typing import Any

_URL_RE = re.compile(r"https?://[^\s)\]>,;\"']+")
_QUANTITY_RE = re.compile(
    r"(?:\b\d[\d,]*(?:\.\d+)?\s?(?:%|°\s?[CF]|ms|s|km|mi|m|kg|USD|EUR|PKR|GBP|INR|JPY|stars?|rows?|records?|items?|points?|days?|hours?|minutes?)\b)"
    r"|(?:[$€£]\s?\d[\d,]*(?:\.\d+)?)",
    re.I,
)
_FILLERS = (
    r"^(?:please|kindly|can you|could you|would you|i want you to|help me(?:\s+to)?|i need you to)\s+",
)
_FIXTURE_NOTE_RE = re.compile(r"source disclosure:.*", re.I | re.S)


def _str(value: Any) -> str:
    return "" if value is None else str(value)


def _clean(text: str) -> str:
    return " ".join(_str(text).split())


def _walk_scalars(value: Any, prefix: str = "", depth: int = 0) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    if depth > 4 or len(found) >= 40:
        return found
    if isinstance(value, dict):
        for key, item in value.items():
            if str(key).lower() in {"raw", "raw_text", "sql", "text", "body"}:
                continue
            found.extend(_walk_scalars(item, f"{prefix}.{key}" if prefix else str(key), depth + 1))
            if len(found) >= 40:
                break
    elif isinstance(value, list):
        for i, item in enumerate(value[:6]):
            found.extend(_walk_scalars(item, f"{prefix}[{i}]", depth + 1))
    elif isinstance(value, (str, int, float, bool)) and value not in (None, "", []):
        found.append((prefix or "value", _clean(str(value))[:160]))
    return found


def _steps(result: dict[str, Any]) -> list[dict[str, Any]]:
    plan = result.get("plan") or {}
    steps = plan.get("steps") if isinstance(plan, dict) else None
    return [s for s in (steps or []) if isinstance(s, dict)]


def _answer_facts(answer: str) -> list[str]:
    facts: list[str] = []
    text = _clean(answer)
    if not text:
        return facts
    pieces = re.split(r"(?<=[.!?])\s+|\n+|(?:\s[-•]\s)", answer)
    fallback: list[str] = []
    for piece in pieces:
        sentence = _clean(piece)
        if len(sentence) < 12 or sentence.lower().startswith("source disclosure"):
            continue
        if _QUANTITY_RE.search(sentence) and sentence not in facts:
            facts.append(sentence[:220])
        elif len(sentence) >= 24 and sentence not in fallback and not sentence.endswith(":"):
            fallback.append(sentence[:220])
        if len(facts) >= 5:
            break
    return facts or fallback[:3]


def build_task_insights(result: dict[str, Any]) -> dict[str, Any]:
    """Build a structured answer card from a serialized TaskResult."""
    answer = _str(result.get("answer"))
    status = _str(result.get("status") or "completed")
    steps = _steps(result)
    trace = result.get("trace") or []

    step_rows: list[dict[str, Any]] = []
    sources: list[dict[str, Any]] = []
    output_facts: list[dict[str, str]] = []
    done_weight = 0.0
    done_count = 0
    fixture_count = 0
    failed_count = 0
    for index, step in enumerate(steps, start=1):
        st = _str(step.get("status") or "pending")
        source = _str(step.get("source") or "")
        cached = bool(step.get("cached"))
        substituted = bool(step.get("substituted_from"))
        if st in {"completed", "substituted"}:
            done_count += 1
            weight = 1.0
            if source == "fixture":
                weight = 0.45
                fixture_count += 1
            elif cached:
                weight = 0.85
            if substituted:
                weight *= 0.85
            done_weight += weight
        elif st in {"failed", "skipped"}:
            failed_count += 1
        row = {
            "index": index,
            "id": _str(step.get("id")),
            "capability": _str(step.get("capability")),
            "tool_id": _str(step.get("tool_id")),
            "tool_name": _str(step.get("tool_name") or step.get("tool_id") or step.get("capability")),
            "status": st,
            "source": source or "not run",
            "cached": cached,
            "substituted_from": _str(step.get("substituted_from") or ""),
            "latency_ms": round(float(step.get("latency_ms") or 0), 1),
            "error": _str(step.get("error") or "")[:300],
            "output_preview": _clean(str(step.get("output") or ""))[:280],
        }
        step_rows.append(row)
        if st in {"completed", "substituted"}:
            sources.append(
                {
                    "tool_id": row["tool_id"],
                    "tool_name": row["tool_name"],
                    "capability": row["capability"],
                    "source": row["source"],
                    "cached": cached,
                    "substituted_from": row["substituted_from"],
                }
            )
            if isinstance(step.get("output"), dict) and len(output_facts) < 8:
                for key, value in _walk_scalars(step["output"]):
                    if len(output_facts) >= 8:
                        break
                    label = f"{row['tool_name']} · {key}"[:80]
                    output_facts.append({"label": label, "value": value})

    answer_facts = _answer_facts(answer)
    urls: list[str] = []
    for url in _URL_RE.findall(answer):
        if url not in urls:
            urls.append(url)
    for step in steps:
        for url in _URL_RE.findall(str(step.get("output") or "")):
            if url not in urls:
                urls.append(url)
    urls = urls[:8]

    # Confidence is a transparent formula over recorded steps, not a claim of truth.
    if steps:
        score = round(100.0 * done_weight / len(steps))
    else:
        score = 55 if status == "completed" and answer.strip() else 15
    if status == "partial":
        score = min(score, 70)
    elif status == "failed":
        score = min(score, 25)
    score = max(0, min(100, int(score)))
    label = "high" if score >= 80 else "medium" if score >= 55 else "low"
    reasons: list[str] = []
    if steps:
        reasons.append(f"{done_count} of {len(steps)} planned step(s) completed.")
        if fixture_count:
            reasons.append(f"{fixture_count} step(s) used deterministic fixture data instead of live data.")
        if any(row["substituted_from"] for row in step_rows):
            reasons.append("At least one step used a substitute provider.")
        if any(row["cached"] for row in step_rows):
            reasons.append("At least one step used a cached response.")
        if failed_count:
            reasons.append(f"{failed_count} step(s) failed or were skipped.")
    else:
        reasons.append("No execution plan was recorded for this answer.")

    capabilities = sorted({row["capability"] for row in step_rows if row["capability"]})
    follow_ups = [
        "Explain the key numbers in this answer in more detail.",
        "Summarize this result in three short points.",
        "Compare the evidence behind each step of this result.",
    ]
    if capabilities:
        follow_ups.append(f"Explain the {capabilities[0]} step and its source in more detail.")
    if status == "failed":
        follow_ups.insert(0, "Explain what extra input would let you execute this request.")

    return {
        "status": status,
        "summary": _clean(re.sub(r"\*\*", "", answer))[:420],
        "confidence": {"score": score, "label": label, "reasons": reasons},
        "answer_facts": answer_facts,
        "output_facts": output_facts,
        "steps": step_rows,
        "sources": sources,
        "links": urls,
        "capabilities": capabilities,
        "follow_ups": follow_ups[:4],
        "can_save_workflow": any(row["tool_id"] for row in step_rows),
        "can_retry": status in {"failed", "partial"} or bool(failed_count),
        "duration_ms": round(float(result.get("duration_ms") or 0), 1),
        "mode": _str(result.get("mode") or ""),
        "reasoning_mode": _str(result.get("reasoning_mode") or ""),
        "warnings": [_str(w) for w in (result.get("warnings") or [])][:6],
        "trace_count": len(trace),
    }


def repair_request(task: str, result: dict[str, Any]) -> tuple[str, list[str], str]:
    """Return a cleaned task, a list of changes, and the next reasoning mode."""
    changes: list[str] = []
    cleaned = _clean(task)
    before = cleaned
    for pattern in _FILLERS:
        cleaned = re.sub(pattern, "", cleaned, flags=re.I).strip()
    if cleaned != before and len(cleaned) >= 3:
        changes.append("Removed filler words from the request.")
    else:
        cleaned = before
    if not changes:
        changes.append("Kept the request text as written.")
    current = _str(result.get("reasoning_mode") or "hybrid")
    next_mode = "none" if current != "none" else "hybrid"
    changes.append(f"Retried with reasoning mode '{next_mode}' (previous run used '{current}').")
    error = _str(result.get("error") or "")
    if error:
        changes.append("Previous error: " + error[:180])
    return cleaned, changes, next_mode


def workflow_graph_from_result(result: dict[str, Any]) -> tuple[str, dict[str, Any] | None]:
    """Turn the executed tool steps of a task into a runnable workflow graph."""
    steps = [
        s
        for s in _steps(result)
        if _str(s.get("tool_id")).strip() and _str(s.get("status")) in {"completed", "substituted"}
    ]
    if not steps:
        return "", None
    nodes: list[dict[str, Any]] = []
    previous: str | None = None
    for index, step in enumerate(steps, start=1):
        node_id = f"step_{index}"
        params = step.get("params") if isinstance(step.get("params"), dict) else {}
        safe_params = {
            str(k): v
            for k, v in params.items()
            if isinstance(v, (str, int, float, bool)) and not (isinstance(v, str) and v.startswith("{{"))
        }
        node: dict[str, Any] = {
            "id": node_id,
            "type": "tool",
            "config": {"tool_id": _str(step.get("tool_id")), "params": safe_params},
            "depends_on": [previous] if previous else [],
        }
        nodes.append(node)
        previous = node_id
    task = _clean(_str(result.get("task")))
    name = ("Workflow: " + task)[:100]
    return name, {"nodes": nodes}


def compare_runs(rows: list[dict[str, Any]]) -> dict[str, Any]:
    if len(rows) < 2:
        return {}
    a, b = rows[0], rows[1]
    return {
        "answer_changed": _clean(a.get("answer") or "") != _clean(b.get("answer") or ""),
        "duration_delta_ms": round(float(b.get("duration_ms") or 0) - float(a.get("duration_ms") or 0), 1),
        "confidence_delta": int(b.get("confidence", {}).get("score") or 0) - int(a.get("confidence", {}).get("score") or 0),
        "faster": "a" if float(a.get("duration_ms") or 0) <= float(b.get("duration_ms") or 0) else "b",
        "more_confident": "a"
        if int(a.get("confidence", {}).get("score") or 0) >= int(b.get("confidence", {}).get("score") or 0)
        else "b",
        "steps_delta": len(b.get("steps") or []) - len(a.get("steps") or []),
    }
