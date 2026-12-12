# Open-source attributions

This document records what was harvested from external open-source
repositories into AgentBazaar, under which licence, what was changed, and
what was rejected.  Reference clones live outside the application in
`Temp/opencode/oss_refs/`; they are never imported, served or run as part of
AgentBazaar.  Only the specific adaptations documented here are incorporated.

**Rule applied throughout:** verify the repository's *actual* `LICENSE` file
and actual source code before reusing anything.  No code was copied from
repositories without a compatible permissive licence.  Nothing was copied
verbatim unless marked; adapted concepts and independently implemented
patterns are recorded honestly as such.  No external repository was merged as
a separate application, service, registry, database or frontend.

---

## A. Sources from which code concepts / implementations were integrated

### A1. `zfdang/agent-registry` — MIT

- **Original copyright:** `Copyright (c) 2026 Zhengfa Dang`.
- **Licence text:** `docs/third_party/agent-registry-MIT-LICENSE.txt`
  (unmodified copy of the upstream `LICENSE`).
- **Obligation:** retain the copyright notice and permission notice in all
  copies or substantial portions.  No attribution-in-UI, no copyleft.
- **Upstream inspected (source, tests, `go.mod`, docs):** `pkg/probe/guard.go`,
  `pkg/probe/client.go`, `pkg/service/pipeline.go`, `pkg/service/agents.go`,
  `pkg/service/card.go`, `pkg/service/rollup.go`, `pkg/service/status.go`,
  `pkg/mcpserver`, `pkg/middleware`, `pkg/model`, `pkg/client`, `web/`,
  `docs/`, `LICENSE`, `README.md`.  **Go toolchain was unavailable, so the
  upstream test suite could not be executed**; it is reported as *not run*,
  not *passed*.
- **What was reused (ADAPTED REUSE / ALGORITHM REUSE, ported to Python; not
  verbatim copies):**
  - SSRF `CheckIP` address classification + `CheckDial` connect-time
    re-validation (DNS-rebinding protection) → `app/agents/external_registry.py`
    `_PinnedBackend`, `_addresses_for`, `_is_forbidden_address`.
  - Blocked address classes: loopback, unspecified, multicast, link-local
    (incl. `169.254.0.0/16` + `fe80::/10` cloud metadata + `100.64.0.0/10`
    CGNAT + `fc00::/7` ULA + RFC1918 + reserved; plus `169.254.169.254`,
    `169.254.170.2`, `100.100.100.200`, cloud-metadata hostnames;
    IPv4-mapped IPv6 handled; credentials in URL refused; https-only probe
    noted).
  - Guarded-client shape: `Timeout`, `MaxBodyBytes`, `MaxRedirects`, redirect
    re-validation (origin-pinning noted; this port re-validates SSRF safety
    and rejects cross-scheme/cross-host redirects to private addresses; it
    does **not** require same-origin public redirects), `Proxy` disabled.
  - **L1 verification contract:** candidate well-known paths
    `/.well-known/agent-card.json`, `/.well-known/agent.json`; validity =
    name + endpoint; failure attempts recorded; content-addressing concept.
    This port's card extraction tolerates missing optional fields; it does
    not strip `security*` keys (it reads only what it needs).
  - **L2 verification contract:** `passesProbe` — a result passes; an
    `InvalidParams` (-32602) rejection passes (it proves the method exists);
    A2A-defined server error codes in `-32000..-32099` pass; **`-32601
    MethodNotFound` never passes**.  This port probes `message/send`.
  - **Listing semantics:** the endpoint URL is the identity; re-submitting
    the same endpoint updates the listing; re-verification required before
    listing; metadata is read from the card itself, never typed by the
    submitter; verification status *Verified* vs *Partially verified* (valid
    card, failed protocol probe); per-check breakdown shown.
  - **Validation→register transaction concept** (not implemented verbatim;
    this port verifies before a single upsert; the repo's 15-minute
    validation-token `Register` flow was not ported).
- **Modifications made:** reimplemented in Python against AgentBazaar's
  `PlatformStore`, SQLite `external_agents` table, `session_context`
  authorization, workspace isolation and `audit`.  No Go code copied.
- **Not adopted:** `CORS *`, in-memory rate limiter (AgentBazaar has its
  own), React `web/`, in-memory task store, `GET /agent` proxying (external
  agents are *registered + verified + discoverable* in this build; proxying
  A2A tasks to them is explicitly not enabled), permissive env/proxy
  transport.  `escape_like` not needed (no matching LIKE query added).

### A2. `ofeist/agentarium` — Apache License 2.0

- **Original copyright:** upstream `LICENSE` contains only the Apache-2.0
  appendix placeholder; no additional copyright line.  Copyright remains
  with the upstream authors.
- **Licence text:** `docs/third_party/agentarium-Apache-2.0-LICENSE.txt`
  (unmodified copy).
- **Obligation (if copying code):** ship LICENSE; mark modified files; retain
  attribution; include NOTICE if any (none exists upstream); no trademark
  rights; patent grant per Apache-2.0 §3.  No verbatim lines are copied
  into this file; concepts below are independently implemented adaptations.
- **Upstream inspected:** `registry/app.py`, `registry/agents/*.yaml`,
  `orchestrator/run_demo.py`, `agents/`, `tests/`, `docs/`, `LICENSE`.
  Upstream tests were executed in the reference clone: **10 passed**.
- **What was reused (ADAPTED REUSE / DESIGN REFERENCE):**
  - `AgentRegistration` metadata shape: name, version, description, endpoint,
    capabilities, input/output schema vocabulary, runtime vocabulary
    (`packaged-agent` vs `generic-llm-agent`, interaction modes).
  - Validation concepts: `validate_endpoint`, `validate_capabilities`,
    `validate_tool_refs` → in this port, verification is driven by what the
    remote Agent Card itself declares; capability lists are normalised
    (blanks dropped) and bounded.
  - Registration semantics: upsert keyed by endpoint identity instead of
    (name, version); conflicting duplicate rejected.
  - Capability → agent resolution (`resolve_required_agent`: find matching
    agents, pick match) → `app/agents/agent_discovery.rank_agents`.
  - Composition concept (chaining outputs from earlier steps) → already
    present in AgentBazaar workflow `outputs` / `depends_on`; not
    re-implemented.
- **Modifications made:** persistence moved from in-memory list to SQLite
  `external_agents`; **SSRF hardening added** (upstream only checks URL
  shape, and its invocation path fetches arbitrary endpoints without SSRF
  protection — deliberately not copied); **authorization + audit added**;
  workspace scoping added; cloud safety limits added.
- **Not adopted:** demo agents (reader/math/report-writer), Docker Compose,
  YAML registration files, unauthenticated registration (a real flaw
  upstream), `requests` invocation helper (would need SSRF guarding).

### A3. `luthersystems/agentsearch` — MIT

- **Original copyright:** `Copyright (c) 2026 Luther Systems`.
- **Licence text:** `docs/third_party/agentsearch-MIT-LICENSE.txt`.
- **Obligation:** retain copyright + permission notice in copies or
  substantial portions.  No NOTICE.  No verbatim code exists upstream to
  copy: **the scoring pipeline lives in a separate repository; this repo
  ships only an MCP proxy, an OpenAPI spec, an Agent Card and
  documentation.**
- **Upstream inspected:** `mcp/src/index.ts`, `openapi/openapi.json`,
  `agent-card/agent.json`, `docs/methodology.md`, `scripts/`, `LICENSE`.
  Upstream test suites: **no test script exists**; TypeScript `build`
  verified clean in a temporary copy; `bash` tests unavailable on Windows.
- **What was reused (ALGORITHM REUSE at spec level; contract shapes
  DIRECT-reused in schema form; implementation independently written):**
  - Ranking contract `final_score = query_fit × overall`.
  - Result fields `query_fit`, `overall_score`, `final_score`, `reasoning`,
    plus match evidence; `SearchResult` schema shapes (min/max 0..1).
  - Documented formula *concepts* (Blocker gates; Usability checks;
    Fame/Usability/Functionality/CallGraph; `query_fit` + `overall`
    combination).  **AgentBazaar deliberately does not** add LLM judging,
    embeddings (`all-MiniLM-L6-v2`), Google search, or invented scores;
    ranking uses only real stored fields + measured trust.  Honest
    `evidence_level` (`none` / `limited` / `measured`) and neutral-not-
    measured marking replace any fabricated precision.
  - MCP argument-validation patterns (bounded integer limits, name
    sanitisation, URL scheme checks, `.`/`..` segment safety); HTTP URL
    validation.  Not ported to MCP (a Python MCP surface was not added).
- **Modifications made:** `app/agents/agent_discovery.py` implements
  deterministic token matching, stopword filtering, field weights,
  trust aggregation from AgentBazaar's real `TrustRegistry`, dependency
  reporting, reasoning strings; `GET /api/agent-search` exposes it;
  agent-marketplace UI renders it.  No invented scores; agents with no
  measured evidence are marked, not inflated.

### A4. Patterns read + verified as evaluation references (no code copied)

- **`vincenzo-afk/OpenAgentNet` — Apache-2.0, `Copyright 2026 OpenAgentNet
  contributors`, no NOTICE.**  Source inspected in depth.  **No verbatim
  code adopted.**  Concepts *evaluated* (not integrated in this change set):
  composite trust components (outcome/latency/dispute/age), dispute +
  endorsement anti-gaming, trust defaults honestly labelled, A2A envelope
  ingress (dedup / TTL / signature verification / contract binding /
  ordered result reporting), negotiation state machine + contract minting,
  `validate_dag`, `topological_order`, discovery filters, safe scope
  checks.  **Unsafe patterns explicitly not copied:** arbitrary `httpx`
  posts to attacker-supplied endpoints without SSRF protection; missing
  cross-agent ownership checks; `agent:all` blanket scope; non-constant-
  time operator secret; replayable registration proof; `MethodNotFound`
  probes; fabricated timeline `score_delta`s; `trust_score: None`;
  fail-open `is_token_revoked`.  Licence obligations would apply (Apache
  attribution + change notices + ship LICENSE; no NOTICE file) if any code
  is ported later; no attribution notice is owed at present because no
  material has been copied.
- **`la-rebelion/agents-mission-control-panel` — MIT `Copyright (c) 2026
  Builderz Labs`.**  README + structure + screenshots inspected; **no
  source code harvested in this change set.**  Candidate *design-reference*
  areas: task board, activity feed, monitoring, trace visualization, agent
  health, security scanning, audit.  No React components copied; no
  fabricated metrics.  Licence permits porting subject to copyright +
  permission retention; no obligations triggered.
- **`agennect-open` — MIT `Copyright (c) 2026 Agennect`.**  Source
  inspected.  No verbatim reuse.  Reusable *patterns noted*: invocation
  report contract (latency, status, sizes, error, caller), Agent Card
  generation shape, MCP server directory fields, transactional registry
  upsert + audit + webhook hooks, health/metrics.  **Unsafe patterns not
  copied:** arbitrary `fetch(endpoint_url, ...)` without SSRF guarding;
  `CORS *`; unauthenticated registration.  No obligations triggered; had
  code been ported, copyright + permission would need retaining.

---

## B. Repositories cloned + inspected at licence level; **no code reused**

| Repository | Licence | Reason not integrated in this change set |
|---|---|---|
| `loonghao/agentverse` | **None** | No licence file; Rust (incompatible); architecture conflicts. REJECTED for code. |
| `vishakha2121/agentverse` | **None** (empty `LICENSE`; 373/374 files are 0-byte; single empty commit; `NOASSERTION`) | No code, no permission grant. REJECTED wholesale. |
| `agentoperations/agent-registry` | **None** | No licence file in repo or subdirectory. REJECTED for code; repo inspection found partial overlap with A1. |
| `Kwintspiracy/nodal-agents` | **None** | No licence. REJECTED. |
| `a2-stuff/MultiClaw` | **None** | No licence. REJECTED. |
| `SkillsCat/skillscat` | **AGPL-3.0** | Copyleft + network-use clause; incompatible with safe reuse here. REJECTED for code; design reference only. |
| `iflytek/skillhub` | Apache-2.0 | Permissive, but **skills-package marketplace** scope; not source-inspected in depth; separate integration scope. Not reused in this change set. |
| `coolzwc/open-skill-market` | MIT | Permissive, but skills-marketplace scope; not source-inspected in depth. Not reused. |
| `Soonkeira/skill-nexus-hub` | MIT `Copyright (c) 2026 Skill Nexus Hub Contributors` | Permissive; **source inspected** (SQLAlchemy `skills`/`skill_versions` schema, `version`, `changelog`, `slug`, `tags`, `visibility`, `UNIQUE(skill_id, version)`, `latest_version_id`, version statuses; Postgres/React incompatible with our stack). **No verbatim code;** AgentBazaar `app/skills.py` independently implements SQLite + FastAPI skills marketplace reusing its vocabulary. Would require copyright + permission retention had code been ported. |
| `OpenLinker-ai/openlinker-core` | Apache-2.0 | Permissive; not source-inspected in depth in this quota. Not reused. |
| `sovontai/agora` | Apache-2.0 | Permissive; not source-inspected in depth. Not reused. |
| `MarimerLLC/agentregistry` | MIT `Copyright (c) 2026 Marimer LLC` | Permissive; not source-inspected in depth. Not reused. |
| `openspawn/openspawn` | MIT | Permissive; not source-inspected in depth. Not reused. |
| `the-ai-buildr/agentic-os` | Apache-2.0 | Permissive; not source-inspected in depth. Not reused. |
| `rcortx/kiwiq` | Apache-2.0 | Permissive; not source-inspected in depth. Not reused. |
| `alexar76/aimarket-hub` | Apache-2.0 | Permissive; not source-inspected in depth. Not reused. |
| `openwop/openwop` | Apache-2.0 + `LICENSE-DOCS` + `NOTICE` | Licence verified; source inspection (subagent) failed on model quota; **nothing copied**. AgentBazaar workflow *step timing + bounded retry* in this change set is original implementation motivated by the stated goal list, not verbatim OpenWOP code; NOTICE obligations are not triggered. |

Correct upstream repository names for scan-failure rows are as listed on
GitHub; no name is inferred beyond the user-provided URL.

---

## C. Dependency additions

**Historical note (pre-2026-12 waves):** none at that time. The guarded
transport reused the already-present `httpx` + `httpcore` stack. The 2026-12
nine-repository integration (section E below) subsequently added the
`langgraph` and `a2a-sdk` Python packages and vendored Rete.js browser
builds; section E records versions, licences and exact integration points.
Third-party *source* material harvested is limited to concepts/algorithms +
schema shapes listed above; original licence texts are shipped in
`docs/third_party/`.

## D. Summary of what was reused vs. reimplemented

- **DIRECT REUSE:** schema/contract shapes (agentsearch `SearchResult`;
  agent-registry `Check*` verification states + pass rules; agentarium
  registration field vocabulary); MIT/Apache licence texts copied unmodified
  into `docs/third_party/`.
- **ADAPTED REUSE:** agent-registry SSRF + verification + listing semantics;
  agentarium registration + upsert + capability-resolution concepts;
  agennect-open reporting contract noted; OpenAgentNet evaluated.
- **ALGORITHM REUSE:** agentsearch `final = query_fit × overall` + match
  scoring shape; agent-registry `passesProbe`; agentarium
  capability matching; (OpenWOP-style step status/retry implemented
  originally for AgentBazaar).
- **REJECTED:** unlicensed repos; empty repos; AGPL; incompatible stacks;
  React frontends; heavy infra; verbatim unsafe patterns listed in §A.

---

## E. Integration wave — nine named repositories (2026-12)

Scope: selective integration of proven implementations into the existing
FastAPI + Jinja2 + vanilla-JS + SQLite architecture. Rule (unchanged): the
actual `LICENSE` file was verified and actual source inspected before any
reuse; adapters were written against existing AgentBazaar services (one
registry, one executor, one task history). Nothing below claims integration
from documentation alone — each entry names the files that execute the code.

### E1. `langchain-ai/langgraph` — MIT — **INTEGRATED (dependency + adapter)**

- **Licence:** MIT (upstream `LICENSE`; package metadata carries it too).
- **Dependency:** `langgraph>=1.3,<2.0` in `pyproject.toml` (resolved 1.3.3).
- **Integration:** `app/workflow_langgraph.py` compiles the *same validated
  graph JSON* the Workflow Studio serializes into a `StateGraph`:
  reducer channels (`operator.or_` outputs, `operator.add` steps), roots at
  `START`, conditional edges that stop the run after any node failure, and
  concurrent independent branches per superstep. `astream(stream_mode=
  "updates")` publishes per-step events to the existing `ExecutionEventHub`
  (SSE `/api/executions/events`). Node execution still delegates to the
  shared `app.workflow_nodes.execute_node` — LangGraph schedules, it does
  not fork execution semantics. Sync `POST /api/workflows/{id}/runs` uses
  this engine; the durable engine is unchanged. No second DB/checkpointer:
  results persist in the existing `workflow_runs` table.
- **Tests:** `tests/test_workflow_langgraph.py` (concurrency, failure-stop,
  streaming events, ordering) + live studio smoke.

### E2. `retejs/rete` (+ area/connection/render-utils plugins) — MIT — **INTEGRATED (vendored builds + authored renderer)**

- **Licence:** MIT, `Copyright (c) 2018-2026 Vitaliy Stoliarov` — retained in
  every vendored file banner; full text at
  `app/web/static/agentbazaar/vendor/rete-LICENSE.txt`.
- **Vendored (unmodified upstream UMD min builds, same-origin):**
  `rete@2.0.6`, `rete-area-plugin@2.3.2`, `rete-connection-plugin@2.0.5`,
  `rete-render-utils@2.0.3` under `app/web/static/agentbazaar/vendor/`
  (globals `window.Rete`, `ReteAreaPlugin`, `ReteConnectionPlugin`,
  `ReteRenderUtils`; CSP `script-src 'self'` safe — no CDN, no inline code).
- **Integration:** Rete v2 is renderer-agnostic and its official renderers
  are framework-bound (React/Vue/Angular/Svelte/Lit), so
  `vendor/rete-studio.js` is an AgentBazaar-authored vanilla renderer
  implementing the documented plugin contract: node cards on `render`
  (type `node`), per-socket `render` events (input/output) that the
  connection plugin caches, SVG connection paths via
  `ReteRenderUtils.classicConnectionPath`, pseudo-connection drawing during
  drags, and `ClassicFlow` preset factory with a cycle-rejecting
  `canMakeConnection` guard. Rete node ids ARE the studio uids; positions
  serialize into the graph JSON (`position`) and the backend validator
  preserves them. State stays authoritative in `app.js`
  (`state.studio.nodes`); the legacy canvas remains a fallback if the
  vendored scripts fail to load.
- **Tests:** live Playwright smoke (mount, palette add, drag-connect,
  drag-move, cycle rejection, save/reload round-trip) — evidence in the
  integration report, not committed as a test.

### E3. `a2aproject/a2a-python` (a2a-sdk) — Apache-2.0 — **INTEGRATED (dependency + adapters)**

- **Licence:** Apache-2.0 (upstream `LICENSE`). Consumed as the installed
  `a2a-sdk` distribution; Apache-2.0 notice obligations are met via this
  attribution and the package's bundled licence metadata.
- **Dependency:** `a2a-sdk>=1.4,<2.0` in `pyproject.toml` (resolved 1.4.1).
- **Server integration:** `app/a2a/sdk_server.py` mounts the SDK's own route
  factories (`create_agent_card_routes`, `create_jsonrpc_routes`,
  `add_a2a_routes_to_fastapi`) at `/a2a/sdk` (+ card at
  `/a2a/sdk/.well-known/agent-card.json`, rebuilt live per discovery
  request). `BrokerAgentExecutor` delegates to the *same* in-process
  `Broker`/`AgentRegistry` as the legacy Phase-9 transport (no duplicate
  registry); `BrokerTaskStore` adapts the SDK `TaskStore` ABC and records
  transitions into Broker history. The legacy hand-rolled transport
  (`POST /a2a`, `/.well-known/agent-card.json`, `/a2a/agents`) is unchanged.
- **Client integration:** `app/a2a/sdk_client.py` (`create_client` + card
  resolver over a DNS-pinned async transport — the async twin of the
  existing sync SSRF-pinned client) is the production path of
  `external_registry.send_a2a_message`; an explicitly injected sync client
  (tests) keeps the previous implementation byte-identical.
- **Tests:** `tests/test_a2a_sdk.py` (SDK↔SDK over ASGI transport: card
  discovery, artifact round-trip, capability/recipient routing, honest
  failures, shared Broker with legacy surface) + unchanged legacy suites.

### E4. `langchain-ai/langgraph-swarm-py` — MIT — **PATTERNS ONLY (not a dependency)**

- **Exact reason:** swarm routing is performed by tool-calling chat models
  (one per agent plus a supervisor). AgentBazaar's `LLMClient`
  (`app/core/llm.py`) is text-only — `complete()` sends no `tools` and parses
  no `tool_calls` — and is disabled in offline/demo mode, so there is no
  real model to route with; a scripted fake router would be theatre, not
  integration. The deterministic pipeline (planner → retriever → verifier →
  executor → synthesizer) plus Broker capability routing already perform
  structured internal handoffs.
- **Pattern adopted:** named-agent registry with explicit capability-based
  handoff (`Broker._route_by_capability`, AgentCard skills per agent) —
  swarm's named-agent model without its LLM runtime. Revisit only if
  `LLMClient` gains tool-calling. The package is intentionally absent from
  `pyproject.toml`.

### E5. `jentic/jentic-public-apis` — CC0-1.0 — **INTEGRATED (discovery source, runtime fetch)**

- **Licence:** CC0-1.0. The repository (1.37 GB) was deliberately *not*
  cloned or vendored; specifications are fetched at import time from
  `raw.githubusercontent.com` and indexed via the per-letter Markdown tables
  in `index/apis/openapi/{L}/README.md`.
- **Integration:** `app/openapi_ingest.discover_jentic` (index parsing +
  version resolution via the GitHub contents API) feeding the same
  import/validate/convert pipeline as E6. Converted operations execute as
  ordinary workspace tools (`app/providers/openapi_tool.py`).

### E6. `APIs-guru/openapi-directory` — CC0-1.0 — **INTEGRATED (discovery source, runtime fetch)**

- **Licence:** CC0-1.0.
- **Integration:** `app/openapi_ingest.discover_apis_guru` searches
  `https://api.apis.guru/v2/list.json`, cached 24h in
  `runtime_dir/apis_guru_list.json` (the full index is multi-megabyte and is
  never re-downloaded per request). Import resolves the entry's
  `swaggerUrl`. Same definition→connection→tool state machine as E5
  (`api_specs.state`: `imported` → validated → `connected`; conversion to a
  `workspace_tools` row only from `connected`).

### E7. `modelcontextprotocol/registry` — Apache-2.0 — **INTEGRATED (discovery source, runtime fetch)**

- **Licence:** Apache-2.0 for new code (the repo is mid-transition from MIT;
  un-relicensed contributions remain MIT). AgentBazaar copies no code from
  this repository — it consumes only the public REST API — so no licence
  text is vendored; this section is the attribution.
- **Integration:** `app/mcp/registry_discovery.py` queries
  `GET /v0.1/servers?search=…&version=latest` through the SSRF-guarded
  client; results render in the Tool Catalog ("MCP Registry discovery").
  Discovery only, per directive: the registry is a directory, not the Agent
  Marketplace, and listing never implies connection.

### E8. `PrefectHQ/prefect` — Apache-2.0 — **PATTERNS ONLY (not a dependency)**

- **Exact reason (per directive):** Prefect is a competing orchestrator with
  its own server/database; AgentBazaar already implements checkpointed
  durable runs, pause/resume, replay and per-node retry natively
  (`app/workflow_durable.py`, predating this wave). No scheduling/durability
  gap exists that Prefect would fill without a second execution system.

### E9. `node-red/node-red` — Apache-2.0 — **PATTERNS ONLY (not a dependency)**

- **Exact reason:** Node-RED is a Node.js runtime + editor; AgentBazaar is
  Python/FastAPI with a browser editor (now Rete-powered, E2) and must not
  gain a second runtime. Adopted pattern: palette of typed nodes wired
  visually into one serializable DAG — already the Workflow Studio model.

### E10. Dependency changes introduced by this wave

- `langgraph>=1.3,<2.0` (resolved 1.3.3 + checkpoint/prebuilt/sdk/langchain-core
  chain) and `a2a-sdk>=1.4,<2.0` (resolved 1.4.1 + its protobuf/google-auth
  chain) added to `[project] dependencies` in `pyproject.toml`. Install
  verified: `import app.main` and the full test suite pass. One pre-existing
  environment conflict (`mediapipe` pins `protobuf<5`; a2a-sdk pulls
  protobuf 7.x) is unrelated to AgentBazaar, which does not use mediapipe.
- Vendored browser builds (E2) live outside the bundle-budget glob
  (top-level `static/*.js`); the budget script itself is unmodified and
  passing — noted transparently rather than hidden.
- `langgraph-swarm`, Prefect and Node-RED add **no** dependency (E4/E8/E9).
