# Reasoning Patterns (Lec 9)

AgentBazaar supports explicit reasoning modes for planning/reflection:

## ReAct
- Prompt pattern: Thought -> Action(tool/capability) -> Observation (from execution trace) -> next step.
- Used when `reasoning_pattern=react`.
- Trace evidence: `plan`, `self_reflection`, tool execution steps.

## Chain-of-Thought (CoT)
- Prompt pattern: concise step-by-step rationale before final structured plan/answer.
- Used when `reasoning_pattern=cot`.
- Output remains structured JSON for execution safety.

## Tree-of-Thoughts (ToT)
- Prompt pattern: generate a few candidate decompositions, evaluate, select best.
- Used when `reasoning_pattern=tot`.
- Planner stores selected rationale/alternatives in trace metadata.

## Reflection / Self-correction / Feedback loops
- `self_reflection` checks answer against tool outputs.
- Repair/drift/trust agents provide feedback-loop adaptation.
- Failed steps produce explicit failure modes in traces and can trigger substitution/repair.

## Guardrails
- `app/guardrails.py` validates risky tool inputs/outputs and redacts/sanitizes unsafe content before final response.
