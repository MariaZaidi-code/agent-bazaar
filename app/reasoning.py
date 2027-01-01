from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"

ALIASES = {
    "chain-of-thought": "cot",
    "chain_of_thought": "cot",
    "tree-of-thought": "tot",
    "tree_of_thoughts": "tot",
    "tree-of-thoughts": "tot",
    "zero-shot": "zero_shot",
    "zeroshot": "zero_shot",
    "few-shot": "few_shot",
    "fewshot": "few_shot",
}

SUPPORTED = ["zero_shot", "few_shot", "react", "cot", "tot"]

FEW_SHOT_EXAMPLES = """Examples (format only):
Task: "What's the weather in Lahore tomorrow?"
{"reasoning_pattern":"few_shot","thought":"Need coordinates then forecast.","alternatives":[],"subgoals":[{"capability":"GeocodeLocation","description":"Geocode Lahore","intent":"location lookup","slots":{"location":"Lahore"},"depends_on":[],"branch":"weather"},{"capability":"GetWeatherForecast","description":"Forecast for Lahore tomorrow","intent":"weather forecast","slots":{"location":"Lahore","date":"tomorrow"},"depends_on":["g1"],"branch":"weather"}]}
Task: "Convert 100 USD to PKR"
{"reasoning_pattern":"few_shot","thought":"Single currency conversion capability.","alternatives":[],"subgoals":[{"capability":"ConvertCurrency","description":"Convert 100 USD to PKR","intent":"currency conversion","slots":{"amount":100,"from_currency":"USD","to_currency":"PKR"},"depends_on":[],"branch":"currency"}]}"""

PATTERN_NOTES = {
    "zero_shot": "Use zero-shot reasoning: go directly to the best plan with no examples.",
    "few_shot": "Use few-shot reasoning: follow the provided examples' format and produce the best plan.",
    "react": "Use ReAct style: briefly reason as Thought/Action/Observation steps, then output the plan.",
    "cot": "Use Chain-of-Thought: provide concise step-by-step reasoning before the final plan.",
    "tot": "Use Tree-of-Thoughts: consider 2-3 alternative decompositions, pick the best, then output the plan.",
}


@dataclass
class ReasoningSelection:
    requested: str
    pattern: str
    mode: str


def normalize_pattern(value: str | None, default: str = "react") -> str:
    raw = (value or default or "react").strip().lower().replace(" ", "_").replace("-", "_")
    raw = ALIASES.get(raw, raw)
    if raw in SUPPORTED:
        return raw
    fallback = (default or "react").strip().lower().replace(" ", "_").replace("-", "_")
    fallback = ALIASES.get(fallback, fallback)
    return fallback if fallback in SUPPORTED else "react"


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
    pattern = normalize_pattern(pattern)
    system_t = load_prompt("planner_system.txt") or "You are the AgentBazaar planning agent. Return JSON only."
    user_t = load_prompt("planner_user.txt") or "Task: {task}\nPattern: {pattern}\nCapabilities: {capabilities}\nContext: {context}"
    examples = FEW_SHOT_EXAMPLES if pattern == "few_shot" else ""
    note = PATTERN_NOTES.get(pattern, PATTERN_NOTES["react"])
    system = render_prompt(system_t, pattern=pattern, pattern_note=note, examples=examples)
    if "{pattern_note}" not in system_t:
        system = system.rstrip() + "\n" + note
    if examples and "{examples}" not in system_t:
        system = system.rstrip() + "\n\n" + examples
    user = render_prompt(user_t, task=task, pattern=pattern, capabilities=capabilities, context=context or "(none)")
    return system, user


def reflection_prompts(*, task: str, answer: str, tool_results: str, pattern: str) -> tuple[str, str]:
    pattern = normalize_pattern(pattern)
    system_t = load_prompt("reflection_system.txt") or "You are a careful verifier. Return JSON."
    system = render_prompt(system_t, pattern=pattern)
    if "{pattern}" not in system_t:
        system = system.replace("{pattern}", pattern)
    user = (
        f"Task: {task}\nReasoning pattern: {pattern}\n\nAnswer:\n{answer}\n\nTool results:\n{tool_results}\n\n"
        "Respond with JSON: {\"verdict\":\"ok|issue\",\"issue\":\"\",\"confidence\":0.0,\"reasoning_pattern\":\"" + pattern + "\"}"
    )
    return system, user
