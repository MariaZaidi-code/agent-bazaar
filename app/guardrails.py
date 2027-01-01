"""Minimal guardrails for tool/LLM inputs and outputs (Lec 11)."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

PII_RE = re.compile(r"\b([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
SECRET_RE = re.compile(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*([^\s,;]{6,})")
INJECTION_RE = re.compile(r"(?i)(ignore previous instructions|system prompt|developer message|exfiltrate|rm -rf|drop table)")

@dataclass
class GuardrailResult:
    ok: bool = True
    action: str = "allow"  # allow|sanitize|block
    reasons: list[str] = field(default_factory=list)
    sanitized_text: str | None = None

def check_user_input(text: str) -> GuardrailResult:
    reasons=[]; t=text or ""
    if INJECTION_RE.search(t): reasons.append("prompt_injection_pattern")
    if len(t) > 20000: reasons.append("input_too_large")
    return GuardrailResult(ok=not reasons, action=("block" if reasons else "allow"), reasons=reasons)

def sanitize_output(text: str) -> GuardrailResult:
    t=text or ""; reasons=[]
    if SECRET_RE.search(t):
        t=SECRET_RE.sub(lambda m: f"{m.group(1)}=[REDACTED]", t); reasons.append("secret_redacted")
    # keep emails only when clearly present in source context? default redact to be safe
    if PII_RE.search(t):
        t=PII_RE.sub("[REDACTED_EMAIL]", t); reasons.append("pii_redacted")
    return GuardrailResult(ok=True, action=("sanitize" if reasons else "allow"), reasons=reasons, sanitized_text=t)

def check_tool_args(tool_name: str, args: dict) -> GuardrailResult:
    blob=str(args)
    if len(blob) > 20000: return GuardrailResult(False,"block",["tool_args_too_large"])
    if SECRET_RE.search(blob): return GuardrailResult(False,"block",["secret_in_tool_args"])
    return GuardrailResult(True,"allow",[])
