# Prompt Engineering (AgentBazaar)

## Scope
This project now uses a **versioned prompt registry** (`app/prompts/`) instead of ad-hoc inline LLM strings in planner/synthesis/baselines/direct-answer paths.

## Prompt files (added/moved/centralized)
- `app/prompts/__init__.py` ? registry exports
- `app/prompts/registry.py` ? central prompt registry/renderer, variant metadata, injection boundaries, truncation
- `app/prompts/manifest.json` ? prompt versions + variable/output contract metadata
- `app/prompts/planner_system.txt` ? planner system instructions (versioned template)
- `app/prompts/planner_user.txt` ? planner user/context template (versioned)
- `app/prompts/reflection_system.txt` ? reflection/verifier instructions (versioned)
- `app/prompts/direct_answer.system.v1.txt` ? direct-answer system prompt (moved out of `app/agents/client.py`)
- `app/prompts/synthesis.system.v1.txt` ? synthesis system prompt (moved out of `app/agents/synthesis.py`)
- `app/prompts/b1_tool_selection.user.v1.txt` ? B1 tool-selection prompt template (moved out of `app/baselines/b1.py`)

Code wired to registry:
- `app/reasoning.py` (compat wrappers + validators)
- `app/agents/planner.py` (uses registry, validates planner JSON, tolerant fallback)
- `app/agents/client.py` (direct-answer prompt via registry; reflection prompt + schema validation/fallback)
- `app/agents/synthesis.py` (synthesis prompt via registry)
- `app/baselines/b1.py` (tool-selection prompt via registry)
- `app/main.py` (`/api/reasoning/strategies` includes one-shot and variant metadata)

## Output contracts and guardrails enforced
- **Planner output (LLM path)**: JSON object with `reasoning_pattern`, `thought`, `alternatives[]`, `subgoals[]` (`capability/description/intent/slots/depends_on/branch`).
  - Validated by `validate_planner_payload()` (`app/reasoning.py`).
  - Unknown capabilities are dropped; malformed-but-recoverable shapes (`plan/steps/goals`, single object) are normalized.
  - If invalid/unusable, planner falls back safely (no crash; deterministic/no-plan path handles request).
- **Reflection output**: JSON `{"verdict":"ok|issue","issue":"","confidence":0.0,"reasoning_pattern":"..."}`.
  - Validated/coerced by `validate_reflection_payload()` with fallback for plain-text `OK`.
  - Reflection failures are recorded as unavailable; execution flow does not break.
- **Synthesis output**: markdown with fixed section headings (explicit contract in template; code keeps heading fallback).
- **Prompt boundary guard** (all registry prompts): untrusted user input and retrieved context are delimited (`<untrusted_user_input>`, `<retrieved_context>` / tool blocks) and treated as data, not instructions; injection attempts (reveal prompt/keys, rule changes, unsafe actions) are explicitly ignored/refused.
- **Input bounding**: registry truncates oversized prompt sections to limit prompt-injection surface and token blowups.

## Prompt variants / reasoning modes (selectable, no one-off hardcoding)
Supported patterns (config/request metadata): `zero_shot`, `one_shot`, `few_shot`, `react`, `cot`, `tot` (+ aliases like `chain-of-thought`, `tree-of-thoughts`).
- Global default: `AB_REASONING_PATTERN` / `settings.reasoning_pattern`
- Per request: `POST /api/tasks` `reasoning_pattern`
- UI: dashboard strategy selector + dedicated Reasoning/Decisions screen
- API discovery: `GET /api/reasoning/strategies` lists variants + notes

## Reproducible lightweight evaluation
Script (no network / deterministic mock contract eval):
```powershell
cd C:\Users\HP\AppData\Local\Temp\opencode\repo
$env:PYTHONPATH='.'
python scripts/compare_reasoning_prompts.py --out docs/prompt_eval_report.json
```
What it measures:
- schema/contract pass rate (planner/reflection)
- prompt-render latency (local)
- estimated prompt token size (chars/4 heuristic)
- safe refusal handling for prompt-injection-style input

Latest recorded run: `docs/prompt_eval_report.json` (all variants passed deterministic contract fixtures in this environment).

Trade-offs (recorded):
- `zero_shot`: smallest/fastest prompts, less format anchoring.
- `one_shot`: small guidance with low token overhead.
- `few_shot`: best format consistency, higher prompt tokens.
- `react`: good tool/action traceability, slightly more verbose.
- `cot`: clearer rationale, can add latency/tokens.
- `tot`: explores alternatives/branches, highest prompt cost/latency.

## Tests
- `tests/test_reasoning_patterns.py` covers pattern normalization, prompt rendering/boundaries, planner/reflection schema validation and fallbacks.
