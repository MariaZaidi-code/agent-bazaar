# Groq-Powered Agent Creation Engine — Implementation Plan

**Status:** PLANNING ONLY (no code changes in this phase) · **Date:** 2026-12-13
**Verified against:** live repo (`main` @ `e0d7840` + QA-pass changes), Groq API (live probe),
Agno/Pydantic AI/LangGraph official docs and repositories.

## Executive recommendation

**Primary approach: lightweight adapter on the existing stack first; Pydantic AI (slim) as the
Phase-5 execution-loop candidate. Do not adopt Agno as a platform. Keep LangGraph solely as the
DAG engine (its current role).**

Rationale in one paragraph: AgentBazaar already has an OpenAI-compatible LLM client with a Groq
preset, a validated agent-creation backend (draft → publish → install → bounded execution),
a tool registry the LLM must not be allowed to invent beyond, and LangGraph DAG execution.
Configuration *generation* is a single structured-output LLM call — the existing client already
supports `json_object` mode, caching, and timeouts. The genuinely new capability worth buying
is a *typed tool-calling loop* for runtime reasoning, and Pydantic AI (`pydantic-ai-slim[groq]`)
is the smallest, best-fitting library for that (typed tools wrapping existing providers, typed
outputs validated against agent schemas, native Groq JSON-schema outputs on current models).
Agno is a full alternative platform (AgentOS, its own persistence/UI/scheduler) — adopting it
would duplicate Marketplace, My Agents, Workflow Studio, scheduling, and persistence.

---

## A. Current architecture assessment

### What exists and works (verified in this repo, 2026-12-13)

| Area | Implementation | Reuse verdict |
|---|---|---|
| LLM client | `app/core/llm.py` `LLMClient`: httpx OpenAI-compatible chat completions; presets `groq` (`https://api.groq.com/openai/v1`), `gemini`, `openrouter`; JSON mode via `response_format`; response cache; `parse_json_object` helper | **Reuse as-is** for generation calls |
| LLM config | `app/config.py` `Settings` (pydantic-settings, `AB_` env prefix + optional `.env`): `llm_provider` (default `"none"`), `llm_api_key` (`AB_LLM_API_KEY`), `llm_base_url`, `llm_model`, `llm_timeout_seconds` (45s) | Reuse; needs Groq key bridge (below) |
| Example config | `config/settings.example.yaml`: provider groq, model `llama-3.3-70b-versatile` | **Stale** — that model is no longer served by Groq (verified live, §D) |
| Local config | `config/settings.yaml` (gitignored) currently selects Gemini — note: the FastAPI `Settings` does **not** read this YAML (env-only); it feeds the legacy `src/agent_bazaar` package | Document, do not build on it |
| Agent registry | `PlatformStore` agents/installations tables; seeded catalogue in `app/platform.py`; runtime specialist registry in `app/services.py` (planner/retriever/verifier/executor/synthesizer/repair/trust/drift + research/data/api/document specialists) | Reuse; no new registry |
| Agent creation | Wizard (My Agents → Register agent): name/category/visibility/summary/instructions + tool checkboxes (max 30, unknown IDs rejected by backend) → draft → publish → install (`POST /api/agents`, `/publish`, `/install`) | Reuse; add LLM generation *into* this wizard |
| Agent execution | Bounded installation runs (`POST /api/installations/{id}/runs`): planner decomposes the user request, only the agent's tools are eligible, tool outputs validated against schemas, results persisted as trace tasks | Reuse as the execution path for created agents |
| LLM-assisted planning | Planner already supports LLM decomposition (`reasoning_mode=llm/hybrid`, `Planner._llm_plan`) gated on `LLMClient.enabled` | Reuse — Groq lights this up with no new engine |
| Tools/providers | 158-tool registry (`app/data/tools.json` + provider classes in `app/providers/`), versioned cache, circuit breakers, mirrors excluded from primary selection | Reuse; generation may only reference these IDs |
| DAG engine | LangGraph (`app/workflow_langgraph.py`) executing validated graphs through shared `execute_node` (`app/workflow_nodes.py`); durable runner in `app/workflow_durable.py` | Keep authoritative; no second engine |
| Ontology | 214 concepts / 85 capabilities; GraphRAG retriever with governed synonyms (`app/knowledge/retrieval.py`); proposal pipeline adapter → normalization → mapper → SHACL → auditor → human review → promotion (`app/ontology*`, `app/integration/*`) | Reuse for mapping + governance |
| A2A | Official `a2a-sdk` routes + internal broker (`app/a2a/broker.py`); coordinator endpoint persists task/handoff/result messages | Reuse for multi-agent created agents |
| Auth/workspace | Session cookies, CSRF, workspace-scoped everything, encrypted API keys server-side (masked previews only) | Reuse |
| MCP | MCP server registry + runtime registry in `app/mcp/` | Reuse; MCP tools are candidate tool bindings |

### What is broken / missing for this initiative

1. **LLM is disabled in the running app**: `llm_provider` defaults to `"none"`, `AB_LLM_API_KEY`
   is unset, and `Settings` has no mapping from the conventional `GROQ_API_KEY` env var.
   The environment *does* contain a working `GROQ_API_KEY` (verified live, §D) — it is simply
   not wired into `Settings.llm_api_key`.
2. **Configured Groq model is gone**: `llama-3.3-70b-versatile` (example config) is not in
   Groq's current `/models` list. Model selection must be refreshed and verified.
3. **No tool-calling loop**: `LLMClient` does single-shot completions (no function/tool calls,
   no streaming, no retry policy beyond httpx timeout). Today's agents execute via the
   deterministic planner + bounded tools — sound, but LLM-driven dynamic tool selection does
   not exist yet.
4. **No generation UX**: the creation wizard is fully manual (user writes instructions and
   ticks tools). There is no "describe the agent you want" → proposed config flow.
5. **Agent records carry no model pinning**: agent versions store capabilities/instructions but
   no provider/model fields, so per-agent Groq model selection needs a small schema addition
   (or a config JSON field — see §G).

## B. Framework comparison

Evidence from official repos/docs fetched 2026-12-13.

| Criterion | Agno (`agno-agi/agno`) | Pydantic AI (`pydantic/pydantic-ai`) | LangGraph (`langchain-ai/langgraph`) |
|---|---|---|---|
| Agent creation | Agents/teams defined in Python; no-code UI exists **inside AgentOS** (its own platform) | `Agent(...)` programmatic; YAML/JSON agent specs supported | Graph/state-machine definition in code; no agent-creation UX |
| Groq support | First-class: `agno.models.groq.Groq(id="openai/gpt-oss-120b")`, guarantees `GROQ_API_KEY` env, recommends gpt-oss-120b/20b | First-class: `Agent('groq:<model>')` / `GroqModel`, `GROQ_API_KEY`, custom `GroqProvider(api_key=..., http_client=...)`; native `json_schema` structured output on `openai/gpt-oss-*` and `qwen/qwen3.8-*`, `json_object` fallback elsewhere | Via `langchain-groq` (`ChatGroq`) or any OpenAI-compatible client with Groq base URL; not a first-class citizen here |
| Tool integration | Own tool registry + MCP + toolkits; AgentBazaar tools would need re-wrapping | Typed `@agent.tool` functions; dependencies injected via `RunContext`; existing providers wrap cleanly as typed tools | Tools as nodes/functions within graphs; wrapping needed |
| Structured outputs | Pydantic output models supported | Best-in-class: `output_type` validated by Pydantic (project already depends on Pydantic ≥2.5 for *all* schemas) | Structured output via langchain utilities; less type-strict |
| Multi-agent | Teams/delegation native | Sub-agents/delegation patterns; harness capabilities | Graphs + swarm patterns; strongest for explicit orchestration |
| Workflow/DAG | Own workflows product (routing/conditions/loops) — **directly duplicates Workflow Studio + LangGraph engine** | LangGraph-style control via Pydantic Graph (separate package); durable execution via Temporal/DBOS/etc. | **Already the DAG engine here** (`langgraph>=1.3,<2.0` pinned, 1.3.3 installed and proven) |
| Persistence | AgentOS + PostgreSQL templates, sessions/memory stores — second persistence stack | Your choice: message-history persistence adapters, durable engines optional | Checkpointers (own saver interfaces to SQLite/Postgres) |
| Reliability | Retries/fallback models documented | Model fallback, retry-on-model-errors, SDK-level retries (AsyncGroq `max_retries=2` default), service-tier controls | Retry policies per node; durable runs via our existing durable runner pattern |
| Security | AgentOS auth/RBAC — another auth system to reconcile with AgentBazaar sessions | Credential stays server-side via provider object; tools are your functions (allowlist by construction); sandboxed code via Monty (separate pkg) | Tool calls are your functions; no added sandbox |
| FastAPI fit | Runs as its own service (AgentOS) beside FastAPI — two stacks | Library inside the existing FastAPI app; async-first; shares Pydantic models with API schemas | Already inside the app |
| Licensing | Apache-2.0 | MIT (repo license badge) | MIT |
| Dependencies | New platform deps + Postgres-oriented templates; telemetry phone-home (disable via `AGNO_TELEMETRY=false`) | `pydantic-ai-slim[groq]` — slim install; groq SDK (already present transitively, 1.6.0) | Already a pinned core dependency (1.3.3 installed); `langchain-groq` would be new |
| What to import | Nothing (reference only: AgentOS concepts already mirrored by our coordinator/approvals) | `Agent`, `GroqModel`/`GroqProvider`, typed tools, `output_type` — as an **adapter behind our registries** | Already imported; keep as DAG engine only |

**Conflicts to avoid importing:** Agno's AgentOS/persistence/scheduler/UI (duplicate platform —
the exact "second engine/registry" failure mode this project forbids), Pydantic AI Harness
coding-agent capabilities (filesystem/shell workspaces — arbitrary-code risk, out of scope),
LangGraph checkpointers (would duplicate `workflow_durable` checkpoints).

## C. Final recommendation

**Primary: lightweight adapter on the existing stack now; Pydantic AI slim as the Phase-5
execution-loop adapter. Reject Agno-as-platform; keep LangGraph as DAG engine only.**

1. **Config generation (Phases 2–4):** reuse `LLMClient` (httpx, OpenAI-compatible) with the
   Groq preset. One structured call: user description + catalogue excerpts (real tool IDs,
   ontology capabilities) → JSON config → Pydantic validation → existing
   `POST /api/agents` draft creation. No new dependency.
2. **Runtime reasoning (Phase 5, optional but planned):** introduce
   `pydantic-ai-slim[groq]` behind a narrow adapter (`app/agents/llm_runtime.py`, proposed):
   each created agent's registered tools become typed Pydantic AI tools backed by the *same*
   provider registry calls used today; `output_type` is a generated Pydantic model from the
   agent's output schema; the loop may only call allowlisted tools; every tool result is the
   real provider return value persisted through the existing trace/audit path. If the adapter
   proves unnecessary in practice (planner-LLM mode suffices), it can be dropped without
   touching registries or the DAG engine.
3. **Agno:** reference implementation only (its Groq model guidance and team/delegation UX
   patterns informed this plan). Do not embed AgentOS.
4. **LangGraph:** unchanged — authoritative DAG/workflow engine; created agents join it as
   ordinary agent nodes through existing installations.

## D. Groq integration plan (verified facts)

Live verification performed 2026-12-13 against `https://api.groq.com/openai/v1` using the
existing environment key (value never printed/logged):

- `GET /models` → **200**, 11 models. Chat-capable: `openai/gpt-oss-120b`,
  `openai/gpt-oss-20b`, `openai/gpt-oss-safeguard-20b`, `qwen/qwen3.8-27b`, `allam-2-7b`
  (plus prompt-guard, whisper, orpheus non-chat models).
- `llama-3.3-70b-versatile` (current example config) is **not served anymore** — must be replaced.
- Chat completion probes: `qwen/qwen3.8-27b` → 200 with correct content, `response_format:
  json_object` works. `openai/gpt-oss-120b` → 200 but is a reasoning model: with
  `max_tokens=16` content was empty (35 reasoning tokens consumed); with `max_tokens=512`
  content returned correctly. **Implication:** generation calls need generous `max_tokens`
  headroom (≥1024) or the faster non-reasoning `qwen/qwen3.8-27b`.
- Agno's own Groq guidance recommends `openai/gpt-oss-120b` (general) / `gpt-oss-20b` (fast),
  consistent with the live catalogue. Pydantic AI docs: native `json_schema` strict outputs
  supported on `openai/gpt-oss-*` and `qwen/qwen3.8-*`; `json_object` fallback elsewhere.

**Configuration plan (Phase 2, no secret handling changes):**

- Keep the key where it already is: environment variable `GROQ_API_KEY` (server-side only).
  Add a small bridge in `Settings` (proposed): when `llm_provider == "groq"` and
  `llm_api_key` is empty, fall back to `GROQ_API_KEY` from the environment. This reuses the
  existing key with **no new storage, no frontend exposure, no hardcoding**.
- Set defaults via env (`AB_LLM_PROVIDER=groq`, `AB_LLM_MODEL=qwen/qwen3.8-27b` or
  `openai/gpt-oss-120b`) — operators choose; code defaults should be the verified models above.
- Update `config/settings.example.yaml` model names to currently served models.
- `LLMClient` already targets `https://api.groq.com/openai/v1/chat/completions` for the
  `groq` preset, sends `Authorization: Bearer <key>` server-side, caches by
  (provider, model, messages, json_mode), and honours `llm_timeout_seconds`. Gaps to close in
  Phase 2: bounded retries with backoff for 429/5xx (honour `Retry-After`), `max_tokens`
  floor for reasoning models, and structured-error surfacing (status + provider error id,
  never the key) into `LLMResult.error`.
- Model selection UX: creation wizard offers the verified chat models (fetched from
  `GET /models` at runtime where possible, filtered to chat models, cached) with
  `qwen/qwen3.8-27b` pre-selected for config generation; per-agent override stored on the
  agent version (see §G).

## E. Architecture diagram

```
                         ┌────────────────────────────────────────────────────────┐
  User (browser)         │  AgentBazaar FastAPI app (existing)                    │
  ─────────────          │                                                        │
  Describe agent ───────►│  POST /api/agents/generate-config  (NEW, Phase 3)      │
  Review/edit proposal ─►│    └─► app/agents/creator.py (NEW)                     │
  Validate/Test ────────►│          ├─ catalog context: real tool IDs + ontology  │
                         │          │   capabilities (existing registries)        │
                         │          └─► LLMClient.complete(json_mode=True)       │
                         │                └─► Groq API (server-side,             │
                         │                     GROQ_API_KEY env, existing key)   │
                         │  validate proposal (Pydantic schema, tool allowlist   │
                         │  ∩ registry, schema checks)  ──► POST /api/agents     │
                         │  (existing draft → publish → install lifecycle)       │
                         │                                                        │
                         │  Execution (existing bounded path):                   │
                         │   installation run / coordinator / workflow node      │
                         │    ├─ Planner (+ optional LLM decomposition via       │
                         │    │    existing LLMClient/Groq)                       │
                         │    ├─ Phase 5 adapter (optional): Pydantic AI loop    │
                         │    │    with typed tools wrapping provider registry ───┤
                         │    └─ Providers execute REAL operations               │
                         │         (existing app/providers/*, circuit breakers)  │
                         │                                                        │
                         │  Ontology: retriever synonyms + capability mapping;   │
                         │  proposals → Adapter→Normalize→Mapper→SHACL→Auditor   │
                         │  →Human Review→Promotion (existing pipeline)          │
                         │                                                        │
                         │  DAG: LangGraph engine (existing, authoritative)      │
                         └────────────────────────────────────────────────────────┘
```

Key invariant by construction: the LLM proposes **configuration JSON only**. It never executes
tools directly in the generation step, and at runtime any tool-calling loop can only invoke
tools already bound to the agent in the registry — results are provider return values,
validated and persisted through existing trace/audit paths.

## F. File-by-file implementation plan

| File | Change | Reuses | Tests |
|---|---|---|---|
| `app/config.py` | Groq key bridge (`llm_api_key` ← `GROQ_API_KEY` when provider=groq); verified default models; retry/max-token settings | `Settings` env machinery | config unit tests (key set/unset, model defaults) |
| `app/core/llm.py` | Bounded retries (429/5xx, backoff, `Retry-After`), `max_tokens` floor for reasoning models, structured error surface; keep cache + presets | Existing `LLMClient.complete` | httpx MockTransport tests: 429 retry, timeout, JSON mode, cache |
| `app/agents/creator.py` (new) | Generation service: builds catalog context (tool IDs/capabilities/schemas from registries), calls LLM structured, validates proposal (tool allowlist ∩ registry, capability existence, schema sanity), returns proposal + diagnostics | `LLMClient`, `ToolKnowledgeGraph`, ontology capabilities, `parse_json_object` | Offline fake-transport tests: valid proposal, invented-tool rejection, invalid JSON, provider down |
| `app/main.py` | `POST /api/agents/generate-config` (auth + CSRF + workspace-scoped, rate-limited): description (+ optional name/model/tools hints) → validated proposal JSON; never persists directly | Existing route patterns, audit (`agent.config_generated` without prompt secrets) | API tests: auth required, unknown tools rejected, draft not created on LLM failure |
| `app/web/static/agentbazaar/app.js` | Wizard step 0: "Describe the agent you want" textarea + Groq model select (from `GET /api/llm/models` or static verified list) → Generate → prefill wizard fields for review/edit | Existing wizard + tool checkboxes | Vitest for generation-state handling; browser test with live Groq |
| `app/agents/planner.py` | No structural change; LLM decomposition automatically gains Groq when enabled (verify `reasoning_mode=llm` path with Groq preset) | Existing `_llm_plan` | Existing planner LLM tests + live smoke |
| `app/agents/llm_runtime.py` (new, Phase 5 only) | Optional Pydantic AI adapter: typed tools wrapping provider-registry calls, `output_type` from agent output schema, allowlist = agent capabilities, results into existing trace | Provider registry, `services.client` bounded execution semantics | Adapter tests with fake model (`TestModel`) + one real-Groq smoke (skipped without key) |
| `app/platform.py` | Optional: `llm_provider`/`llm_model` columns on agent versions (see §G); generation audit entries already fit `audit_log` | Existing agents/installations tables | Migration + lifecycle tests |
| `config/settings.example.yaml` | Replace retired model names with verified Groq models | — | Config example lint/test if present |
| `tests/test_agent_creator.py` (new) | Generation validation suite (fake transport) | MockTransport patterns from `test_openapi_ingest.py` | — |

No changes to: provider registry, workflow engine, ontology governance pipeline, auth, or the
DAG studio. Agno is not imported anywhere; Pydantic AI (Phase 5 only) is confined to
`llm_runtime.py` behind the existing execution contracts.

## G. Database and persistence plan

- **Generation:** stateless — proposals are returned to the browser and only persist when the
  user saves through the existing `POST /api/agents` (draft version rows unchanged).
- **Optional model pinning:** add nullable `llm_provider`/`llm_model` columns to agent
  *versions* via the existing `ALTER TABLE … ADD COLUMN` migration pattern in
  `PlatformStore` (same style as `workflow_id` on schedules). Null = platform default.
  No other schema changes; installations, traces, workflow runs unchanged.
- **Audit:** generation events audited with agent name + model + tool count only — never the
  prompt secrets or API key. Execution traces already persist inputs/outputs/tool calls.

## H. Frontend plan

1. **Creation wizard (step 0):** "Describe the agent you want" (textarea), optional name,
   Groq model select (verified chat models), Generate button → loading state → proposal
   fills name/summary/instructions/tool checkboxes → existing steps unchanged for review/edit.
   Validation errors from the backend render inline ("unknown tool X — removed").
2. **My Agents:** generated agents appear as normal drafts (no separate UI); detail shows
   provider/model when pinned; test-run unchanged.
3. **Workflow Studio:** no change needed — installed created agents already appear in the
   agent-node installation select (proven in this session with QA Weather Scout).
4. **Settings/API Keys:** no key entry anywhere in the browser; Groq key remains env-only.
   Optionally surface "LLM: Groq • qwen/qwen3.8-27b • connected" status read-only in Admin
   (derived from existing `/api/health`-style status, key never exposed).

## I. Testing strategy

- **Unit:** creator validation (invented tools/capabilities rejected, schema bounds),
  LLMClient retry/cache/error mapping (MockTransport), config bridge.
- **Integration:** generate-config route (auth/CSRF/workspace isolation, draft-on-save only),
  created agent publish→install→bounded run with fixture providers.
- **Live Groq smoke (opt-in, skipped without key):** one generation call asserting JSON
  contract + one `reasoning_mode=llm` planning call; recorded as provider evidence with
  cached/live disclosure, never asserted in CI without credentials.
- **Security:** key absent from API responses/logs/audit (scan), cross-workspace generation
  isolation, prompt-injection regression (description requesting arbitrary tools/code →
  allowlist ∩ registry still enforced; generated instructions cannot widen tool scope).
- **Browser:** headed walkthrough — describe → generate → review → save draft → publish →
  install → test run with real answer → add to Workflow Studio → execute → inspect outputs.
- **Regression:** existing agent lifecycle, planner, workflow, and premium-shell suites.

## J. Phased implementation (each phase independently verifiable)

| Phase | Scope | Completion criteria |
|---|---|---|
| 1 | This plan + architecture/framework research | Plan approved |
| 2 | Groq wiring: config bridge, verified model defaults, LLMClient retries/headroom, example config refresh | `/api/health` reports Groq enabled with verified model; live smoke call returns structured JSON |
| 3 | Generation service + route (`creator.py`, `POST /api/agents/generate-config`) | Fake-transport tests pass; invented tools rejected; no draft persisted on failure |
| 4 | Wizard generation UX + review/edit flow | Browser: describe→generate→prefilled wizard→save draft |
| 5 | Runtime reasoning (optional): Pydantic AI adapter for dynamic tool loops behind allowlists | Adapter tests + one live Groq tool-calling run whose tool results match provider records |
| 6 | My Agents lifecycle for generated agents (model pinning display, retest) | Generated agent passes full lifecycle in browser |
| 7 | DAG integration proof | Generated agent executes as workflow node with upstream `$node.answer` input; final answer persisted |
| 8 | End-to-end workflow + scheduling of generated agent | Scheduled workflow-bound run completes (existing scheduler path) |
| 9 | A2A + ontology governance for generated agents | Coordinator delegates to a generated specialist; ontology proposal (if capability needs mapping) traverses governance pipeline or is honestly refused |
| 10 | Browser/security/regression sweep | Headed tour + full test suite + secret scans clean |

## K. Risks and blockers

- **Model churn (real, observed):** `llama-3.3-70b-versatile` disappeared from Groq's
  catalogue between example-config writing and now. Mitigation: runtime `/models` discovery +
  verified defaults; treat model IDs as configuration, never constants in logic.
- **Reasoning models:** `gpt-oss-*` consume completion tokens as reasoning; small
  `max_tokens` yields empty content (observed). Mitigation: token floors + prefer
  `qwen/qwen3.8-27b` for JSON generation; Pydantic AI docs confirm strict `json_schema`
  support on both families.
- **Rate limits:** free-tier Groq limits can 429 generation bursts. Mitigation: bounded
  retries with backoff, response caching (existing), clear provider-unavailable errors.
- **Prompt injection:** user descriptions and tool descriptions are untrusted text.
  Mitigation: generation output is data-only JSON validated against registries; instructions
  cannot widen tool scope; no code execution from generated content.
- **Framework gravity:** Agno would duplicate persistence/UI/scheduling. Mitigation: rejected
  as a platform (reference only). Pydantic AI Harness coding capabilities (shell/filesystem)
  explicitly out of scope.
- **Cost/latency:** generation calls are single-shot and cached; runtime LLM planning is
  opt-in per request (`reasoning_mode`), deterministic planner remains default.

## L. Acceptance criteria

1. With `GROQ_API_KEY` present and `AB_LLM_PROVIDER=groq`, health/status reports Groq enabled
   with a currently served model; no key material appears in any API response, log, or audit row.
2. From the wizard, describing "a weather-alert agent" produces a reviewable proposal whose
   tools all exist in the registry; invented tools are rejected with named reasons.
3. Saving the proposal creates a normal draft that can be published, installed, test-run with
   a real answer, and selected as a Workflow Studio agent node executing with upstream input.
4. A generated agent participates in a coordinator handoff with persisted A2A messages.
5. All existing agent/workflow/planner regression suites pass; live-Groq smokes are clearly
   labelled opt-in and skipped (not failed) without credentials.
