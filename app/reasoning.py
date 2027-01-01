from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from app.prompts.registry import (
    INJECTION_GUARD,
    PATTERN_NOTES,
    SUPPORTED_REASONING as SUPPORTED,
    get_prompt_registry,
    normalize_pattern as _normalize_pattern,
)

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
ALIASES = {
    "chain-of-thought": "cot",
    "chain_of_thought": "cot",
    "tree-of-thought": "tot",
    "tree_of_thoughts": "tot",
    "tree-of-thoughts": "tot",
    "zero-shot": "zero_shot",
    "zeroshot": "zero_shot",
    "one-shot": "one_shot",
    "oneshot": "one_shot",
    "few-shot": "few_shot",
    "fewshot": "few_shot",
}

FEW_SHOT_EXAMPLES = get_prompt_registry()._examples_for("few_shot")


@dataclass
class ReasoningSelection:
    requested: str
    pattern: str
    mode: str


def normalize_pattern(value: str | None, default: str = "react") -> str:
    return _normalize_pattern(value, default)


def load_prompt(name: str) -> str:
    path = PROMPTS_DIR / name
    try:
        return path.read_text(encoding="utf-8")
    except Exception:
        return ""


def render_prompt(template: str, **values: Any) -> str:
    out = template
    for k, v in values.items():
        out = out.replace("{" + k + "}", str(v))
    return out


def planner_prompts(*, task: str, pattern: str, capabilities: str, context: str) -> tuple[str, str]:
    system, user, _meta = get_prompt_registry().planner_prompts(task=task, pattern=pattern, capabilities=capabilities, context=context)
    return system, user


def reflection_prompts(*, task: str, answer: str, tool_results: str, pattern: str) -> tuple[str, str]:
    system, user, _meta = get_prompt_registry().reflection_prompts(task=task, answer=answer, tool_results=tool_results, pattern=pattern)
    return system, user


def prompt_metadata() -> dict[str, Any]:
    return get_prompt_registry().list_variants()


def validate_planner_payload(payload: Any, *, allowed_capabilities: set[str] | None = None, pattern: str = "react") -> dict[str, Any]:
    """Validate/normalize planner JSON output. Returns normalized payload or raises ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("planner payload must be an object")
    out = {
        "reasoning_pattern": normalize_pattern(str(payload.get("reasoning_pattern") or pattern), pattern),
        "thought": str(payload.get("thought") or "")[:500],
        "alternatives": [],
        "subgoals": [],
    }
    alts = payload.get("alternatives")
    if isinstance(alts, list):
        out["alternatives"] = [str(x)[:240] for x in alts[:4] if str(x).strip()]
    raw_subgoals = payload.get("subgoals")
    if not isinstance(raw_subgoals, list):
        for key in ("plan", "steps", "goals"):
            if isinstance(payload.get(key), list):
                raw_subgoals = payload.get(key)
                break
        if raw_subgoals is None and isinstance(payload.get("capability"), str):
            raw_subgoals = [payload]
    if not isinstance(raw_subgoals, list):
        raise ValueError("planner payload missing subgoals list")
    for item in raw_subgoals:
        if not isinstance(item, dict):
            continue
        cap = str(item.get("capability") or "").strip()
        if not cap:
            continue
        if allowed_capabilities is not None and cap not in allowed_capabilities:
            continue
        slots = item.get("slots") if isinstance(item.get("slots"), dict) else {}
        deps = item.get("depends_on") if isinstance(item.get("depends_on"), list) else []
        out["subgoals"].append({
            "capability": cap,
            "description": str(item.get("description") or cap)[:300],
            "intent": str(item.get("intent") or cap)[:200],
            "slots": {str(k): v for k, v in slots.items()},
            "depends_on": [str(d) for d in deps if str(d).strip()],
            "branch": str(item.get("branch") or "main")[:80],
        })
    if not out["subgoals"]:
        raise ValueError("planner payload contained no valid subgoals")
    return out


def validate_reflection_payload(payload: Any, *, pattern: str = "react") -> dict[str, Any]:
    if not isinstance(payload, dict):
        text = str(payload or "").strip().lower()
        if text.startswith("ok"):
            return {"verdict": "ok", "issue": "", "confidence": 0.7, "reasoning_pattern": normalize_pattern(pattern)}
        return {"verdict": "issue", "issue": str(payload or "")[:240], "confidence": 0.4, "reasoning_pattern": normalize_pattern(pattern)}
    verdict = str(payload.get("verdict") or "issue").strip().lower()
    if verdict not in {"ok", "issue", "pass", "supported", "fail"}:
        verdict = "ok" if "ok" in verdict else "issue"
    if verdict in {"pass", "supported"}:
        verdict = "ok"
    if verdict == "fail":
        verdict = "issue"
    conf = payload.get("confidence", 0.5)
    try:
        conf_f = float(conf)
    except Exception:
        conf_f = 0.5
    conf_f = max(0.0, min(1.0, conf_f))
    return {
        "verdict": verdict,
        "issue": str(payload.get("issue") or "")[:300],
        "confidence": conf_f,
        "reasoning_pattern": normalize_pattern(str(payload.get("reasoning_pattern") or pattern), pattern),
    }
