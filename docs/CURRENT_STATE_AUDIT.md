# Current State Audit

**Audit date:** 2026-11-30
**Snapshot:** branch `maria`, `HEAD 692c9bd`, heavily modified working tree (24 tracked files modified, multiple untracked docs/tests). Findings describe **the working tree**, not clean `HEAD` or production.
**Method:** Static inspection of routes, persistence, auth, providers, discovery, agents, workflows, documents, frontend, migrations, CI, and the existing docs, plus one full test run and targeted verification. No application code or tests were changed during this pass.

This document replaces the earlier baseline in this file. Where the earlier version said a capability was missing or that focused suites passed, the current status below is verified against the code and the full test run.

---

## Status vocabulary

- **Functional** — an implemented, server-authoritative path exists and is wired to the UI where a UI exists.
- **Partially functional** — a real path exists but is incomplete, narrow, or lacks required lifecycle/edge behavior.
- **UI only** — a page/control exists but is not backed by working behavior.
- **Mocked** — behavior is simulated, in-memory, or placeholder data.
- **Broken** — the intended path fails, including failing tests/CI.
- **Missing** — no implementation.
- **Duplicated** — more than one implementation/contract for the same responsibility.

“Functional” here means the code path exists and is exercised by tests or inspection. It does not certify live provider correctness, external credentials, or production security.

---

## Executive summary

Agent Bazaar is still primarily a **service/tool discovery, composition, execution, and reliability prototype**. That core is real: natural-language planning, graph/ontology-backed candidate retrieval, provider execution with fallback/circuit breakers, Auditor/trust evidence, MCP, traces, documents, and a browser console all exist and are wired through `app/services.py`.

The working tree now also contains a **partial second product layer**: persisted agent definitions/versions/installations, a minimal agent create/publish/install/run flow, versioned linear workflow graphs, and an initial Execution Center. This is genuine work, not a mock. But it is an early foundation, not the full marketplace/orchestration product: there is no agent editor/versioning UI beyond a create form, no integration lifecycle, no semantic knowledge indexing, no visual workflow builder, and workflow runs are not surfaced in the Execution Center.

The **release-blocking reality is now test/CI health, not missing features alone**. The full suite is red:

- **883 collected → 855 passed, 27 failed, 1 skipped.**
- `ruff` reports **115 errors** across `app src tests run.py`.
- The JS bundle budget fails (`app.js` and total JS exceed limits).
- `app/web/static/knowledge-center.js` is syntactically truncated (dead code, not loaded by the shell).
- 19 of the 27 failures are admin-authorization contract drift, 3 are route/response contract drift, and **5 appear to be genuine regressions/gaps** (baseline evaluation, bundle budget, seeded-document task, and two discovery runtime-registration tests).

Earlier audit findings AB-01 (filename-based document exposure) and AB-02 (global task access) are **verified fixed**, with dedicated regression tests. A new authorization gap was found in agent installation (see AB-03 below).

---

## Feature status (current working tree)

| Area | Status | What exists now | Main gap / caveat |
|---|---|---|---|
| Task orchestration | **Functional** | `app/agents/client.py` + `planner.py` decompose tasks, retrieve/rank tools, validate, execute providers, recover/fallback, and assemble answers. Wired in `app/services.py`; exercised by `test_client_integration.py`. | Service/tool orchestration, not a runtime that loads arbitrary user agents. LLM planning is optional. Document questions now require an explicitly selected source (see P1-2). |
| Provider/tool catalogue | **Functional** | `app/data/tools.json` (82 tools), provider classes, `ProviderRegistry` (by provider and by tool), selection/validation, cache, breakers, fixtures. | Marketplace listings are tools/services, not installed AI agents. Some README/UI counts describe older snapshots. |
| Public marketplace workflows | **Partially functional** | `app/public_workflows.py` defines 5 curated task examples; `/api/public/workflows` returns them; UI can prefill a task. | Prompt templates only — no install/configure/version/execute lifecycle; not a builder. |
| Agent Marketplace | **Partially functional** | `PlatformStore` `agents`/`agent_versions`/`agent_installations`; `/api/marketplace/agents` lists public published versions; `/agent-marketplace` renders cards and install actions. | No reviews/ratings, categories/search API beyond list, ownership transfer, or moderation. Install authorization gap (AB-03). |
| My Agents | **Partially functional** | Create draft agent (name/summary/instructions/capabilities), publish latest draft, install into workspace, pause/resume, run installation with allowlisted tools; `/agents` page wired. | No edit/duplicate/new-version/delete flows, no workspace-scoped config editor, no validation/test playground, no version diff/history UI. |
| Agent Studio | **Partially functional** | The create form is the only authoring surface. | No guided builder, input/output schema editor, model/tool/knowledge/memory configuration, or test-run playground. |
| Agent registry / `/api/agents` | **Duplicated / Mocked** | `AgentRegistry` still registers 8 internal placeholders (planner, retriever, verifier, executor, synthesizer, repair, trust, drift). `/api/agents` now returns persisted definitions under `agents` and the placeholders under `runtime_agents`. | Two “agent” concepts share one endpoint. Placeholder handlers are metadata/`{"ok": true}` stubs. `/api/agents/{name}/run` still invokes them. In-memory registry resets on restart. |
| Multi-agent workflows | **Partially functional** | `workflow_definitions`/`workflow_versions`/`workflow_runs`; graph validation (unique node IDs, same-workspace enabled installations, dependency cycles); ordered execution passing prior answers; persisted parent run + steps. `/api/workflows/graph`, `/…/validate`, `/…/runs`. | Linear `depends_on` only; sequential execution; no parallel branches, conditions, retries, approvals, or visual node editor. UI creates an ordered chain from a multi-select. |
| Execution history / trace | **Functional (tasks); Partially functional (workflows)** | `TraceStore` persists task results/events/messages with `owner_user_id`/`owner_workspace_id`; scoped reads across recent/detail/messages/feedback/export/share/analytics. `/runs` lists and inspects task runs. | Workflow runs are API-only (`/api/workflows/{id}/runs`, `/api/workflow-runs/{id}`) and do not appear in Execution Center. No cancel/retry, queue, token/cost accounting, artifacts, or event streaming. |
| Authentication and workspace | **Partially functional** | `PlatformStore`: register/login/logout/session/workspaces/memberships/settings/audit. PBKDF2 passwords, hashed session tokens, guest cookie identity, authenticated-write CSRF. Admin/demo routes workspace-admin gated. | Legacy `AuthManager` still constructed but unused. Demo identity fallback remains. CSRF is only enforced when a session cookie exists (guest mutations skip it by design). Production security review still required. |
| Persistence / database | **Partially functional** | Multiple SQLite stores with WAL via `app/core/db.py`: platform, traces, documents, trust, cache, schedules, auth. Additive `ALTER TABLE` schema guards. | Startup-created schemas; no effective migration chain. `alembic.ini` points at the no-op `migrations/` revision while the real schema lives in unused `alembic/versions/0001_initial.py`. Some state remains in memory. |
| Documents / task knowledge | **Partially functional** | `DocumentStore`: PDF/DOCX/text extraction, chunking, TF-IDF retrieval, tags, visibility, ownership, citations, delete. Upload requires sign-in; access is owner/workspace/public scoped. | No URL ingestion, embeddings/vector retrieval, durable processing state, reindex lifecycle, or agent-level knowledge config. Retrieval is lexical (TF-IDF), not semantic. |
| API discovery | **Partially functional** | `app/discovery`: OpenAPI ingestion/parsing, staging, mapping, checks, generic runtime, Auditor verification gates; UI submission; direct add disabled (410). | Verified providers are integrated into the executable registry only at service-build time via `_integrate_discovered_providers()`; registration during a session does not make them executable until rebuild/restart (two failing tests). Discovery mutation auth uses path-suffix rules that need review. |
| Integrations and credentials | **Missing (integration lifecycle) / Partially functional (keys)** | Built-in providers, MCP client/server, OpenAPI discovery, per-user API-key records. | No `/api/integrations`, no integration entity, no connect → test → expose capabilities → disconnect lifecycle. API-key encryption key is stored in the same SQLite DB as ciphertext; runtime use of per-user keys is unverified. |
| Trust / Auditor / monitoring | **Partially functional** | Auditor claim/probe/drift/trust logic and evaluation; bridges a subset of catalogue tools; trust + breaker data feed UI. | Fixture mode is the default; verification coverage is partial; trust measures request/probe reliability, not factual correctness. Some copy implies broader verification than delivered. |
| Analytics | **Partially functional (backend) / UI only (page)** | `/api/analytics` derives task/tool metrics from owner-scoped results. | No agent/workflow adoption, usage/token/cost, or per-workflow metrics. `/analytics` page is a static placeholder with no target DOM IDs. |
| Scheduling / notifications / webhooks | **Partially functional / Duplicated** | Workspace-scoped `scheduled_runs` in `PlatformStore`, scheduler loop, notifications, webhook settings/delivery, audit. | Legacy `ScheduledRunManager` still constructed; old `/api/scheduled-runs` returns 410. Delivery/configuration needs end-to-end validation. |
| API surface | **Duplicated** | 160 routes (93 GET, 49 POST, 10 DELETE, 7 PUT, 1 PATCH): 136 under `/api/`, 24 HTML. Pydantic request models on many endpoints. | Unversioned (`/api/...`), overlap/aliases (`/marketplace` + `/agent-marketplace`, register/signup, audit-log/audit, settings families), inconsistent response/error/pagination conventions. |
| A2A / MCP | **Partially functional** | MCP protocol/server/client, A2A HTTP + JSON-RPC; providers adapted as MCP tools. | A2A still surfaces placeholder runtime agents. Local MCP adapter advertises empty input properties despite provider schemas. No streaming/push in the A2A card. |
| Frontend shell and pages | **Partially functional** | Jinja shell, responsive CSS, vanilla JS, PWA assets, dashboard, API catalogue, agent marketplace, my agents, workflows, runs, monitor, Trust Center, documents, docs, help. | Large `index.html`/`app.js`; overlapping stylesheets; no component build. Settings/Analytics/Admin are placeholder sections. `knowledge-center.js` is truncated and not loaded. |
| Help / Settings / Analytics / Admin pages | **UI only** | Routes and static sections exist. Backend APIs exist for analytics/admin/settings. | Sections contain no controls/IDs that the renderers target (e.g., `analytics-metrics`, `admin-flags`, `settings-theme`, `settings-account`). Backend data is never rendered on these pages. |
| Deployment / operations | **Partially functional** | Dockerfile, Compose, K8s manifest, `/readyz`, metrics, security headers, PWA offline shell; CI builds container and validates manifests. | Single app container + SQLite volumes; no horizontal scaling/queue. Secrets, backups, migrations, observability posture need review. |
| Tests and CI | **Broken** | Broad backend/API/provider/Auditor/knowledge/utility tests; CI defines lint, JS checks, tests, evaluations, container, knowledge, Auditor jobs. | Full suite red (855/27/1); `ruff` red (115); bundle budget red; `knowledge-center.js` fails `node --check` (not in CI's check list). |
| Frontend preview | **Mocked (separate)** | `frontend-preview/` is a self-contained static design mock with local mock data. | No backend connection. Must not be confused with `app/web/`, the actual Jinja/vanilla-JS product UI. |

---

## Verified fixes since the earlier audit

These earlier findings are addressed in the current tree and covered by tests:

- **AB-01 (document privacy) — fixed.** `DocumentStore.__init__` no longer publicizes by filename. It matches the known seed name **and exact seed text**, only promotes rows owned by `system`/`user_demo`, and quarantines mismatched legacy rows as `legacy_unclaimed`. `tests/test_data_isolation.py` includes a same-name private-upload restart regression test.
- **AB-02 (global task access) — fixed.** `task_results` has owner columns with defaults/migration; reads use `get_result(task_id, owner_user_id, owner_workspace_id)` for recent, detail, messages, feedback, export, share, and analytics. Guests get a per-browser `ab_guest` identity. `tests/test_data_isolation.py` verifies cross-guest 404s and signed-in isolation.
- **Admin boundary — fixed.** Middleware gates `/api/admin/*` and `/api/demo/*` to authenticated workspace admins; discovery mutation suffixes and mapping/verification paths require admin. This is the direct cause of the 19 authorization-contract test failures (tests were written for the old open behavior).
- **Persisted agent foundation — added.** Agent definitions, immutable published versions, workspace installations, install/pause, and allowlisted installation runs exist.
- **Workflow graph foundation — added.** Versioned graphs, validation, persistence, sequential execution with dependency answer passing, and stored runs exist.
- **Initial Execution Center — added.** `/runs` lists and inspects owner-scoped task runs; `/workflows` can create and run linear graphs.
- **Authenticated CSRF — added.** Session-authenticated mutating `/api/` requests require matching `csrf_token` cookie and `X-CSRF-Token` header; `tests/conftest.py` mirrors this for browser-style tests.

---

## Prioritized findings

### P0 — must resolve before calling this releasable

#### AB-03 — Private published agents can be installed by ID
`PlatformStore.install_agent()` (`app/platform.py`, ~line 716) validates only that the requested `version_id` exists and has `status == 'published'`. It does **not** check that the agent is `public`, or that the caller owns it / belongs to its workspace.

Because `publish_agent()` will publish a private agent’s latest draft, a caller who knows `agent_id` + `version_id` can install a private agent into their workspace. The marketplace listing correctly hides it, but install does not enforce the same rule.

**Required behavior:** allow install only when the agent is `public` with a published version, or the caller owns it in the current workspace. Add a negative test (private published agent → 404/403 for another user).

#### AB-04 — Test and CI baseline is red
The full suite is **855 passed / 27 failed / 1 skipped** (883 collected). A red baseline makes every subsequent change ambiguous and blocks CI. Failure groups:

1. **Admin-authorization contract drift (19 tests)** — expected, because endpoints are now admin-gated:
   - `test_auditor_bridge::test_monitoring_and_demo_routes_include_the_real_auditor`
   - `test_overrides::test_override_review`
   - `test_platform_extra::test_override_endpoints`
   - `test_platform_extra2` (4): stats, versions, cache clear, export
   - `test_platform_extra3` (4): stats shape, versions shape, cache-clear status, export shape
   - `test_platform_extra5` (8): webhooks list/create/delete, jobs list/submit/invalid, stats, versions
2. **Route/response contract drift (3 tests)**:
   - `test_api::test_health_and_interface` — marketplace title is now “API catalogue”, test expects “Find tools”.
   - `test_mcp_agents::test_mcp_and_agents` — `/api/agents` now returns persisted definitions (0) and `runtime_agents`; test expects 8 in `agents`.
   - `test_platform_extra::test_agents_endpoints` — same 8-runtime-agent expectation.
3. **Genuine regressions / gaps (5 tests)**:
   - `test_baselines::test_baselines_tie_on_chains_but_not_fault_recovery` — every runner scores `chain_success_rate = 0.8667` (13/15), not 1.0.
   - `test_bundle_budget::test_static_bundle_within_budget` — JS raw 305,472 B > 300,000; gzip 70,472 B > 65,000; `app.js` 225,003 B > 210,000.
   - `test_client_integration::test_document_task_uses_seeded_brief` — task fails with “select a knowledge source before asking a document question”.
   - `test_discovery_pipeline_integration` (2) — a verified definition is not present in the runtime `ProviderRegistry` after `discovery.register(...)`.

**Tooling:** `python -m compileall -q app` passes; `node --check` passes for `app.js`, `platform.js`, `utils.js`; `ruff check app src tests run.py` reports **115 errors** (92 E501, 6 E402, 3 F402, 3 B904, 3 I001, plus B011/B017/F401/B007/F841/B905). `knowledge-center.js` is truncated and fails `node --check`.

#### AB-05 — Database migration path is ineffective
`alembic.ini` sets `script_location = migrations` and `sqlalchemy.url = sqlite:///data/runtime/auth.db`. `migrations/versions/0001_initial.py` is a **no-op** (`upgrade(): pass`). The real schema (`trust_state`, etc.) lives in `alembic/versions/0001_initial.py`, which the configured Alembic environment does not use. Actual application schema is created/altered by store constructors at startup.

**Required behavior:** one canonical migration location and a real baseline that matches the current additive schema before any data-affecting model change.

### P1 — important product/architecture gaps

#### AB-06 — Discovery runtime registration is not applied during a session
`AppServices._integrate_discovered_providers()` converts `VERIFIED` staging definitions into `GenericProvider` instances and registers them with `ProviderRegistry`. It is called at service build time, not from `StagingRegistry.register()`. Therefore a provider verified/registered through the API is staged but not executable until a rebuild/restart. This is the direct cause of the two failing discovery integration tests and is a real functional gap in the “discover → verify → run” story.

#### AB-07 — Explicit knowledge selection broke the seeded-document demo path
`/api/tasks` and installation/workflow runs now pass an explicit document list, and the document provider requires a selected source for document questions (“select a knowledge source before asking a document question”). This is reasonable privacy behavior, but:
- the seeded public brief is no longer auto-attached, so `test_document_task_uses_seeded_brief` fails;
- two of fifteen baseline evaluation tasks now fail (`chain_success_rate = 0.8667`).

**Decision required:** either keep explicit selection and update the demo/tests/evaluation dataset, or reintroduce an explicit, visible “use public seed” default. Do not silently re-enable broad auto-attach.

#### AB-08 — Settings, Analytics, and Admin pages are non-functional shells
The templates contain static placeholder cards. The JS renderers target IDs that do not exist (e.g., `settings-theme`, `settings-contrast`, `settings-notifications`, `settings-account`, `analytics-metrics`, `admin-flags`). Backend APIs (`/api/analytics`, `/api/admin/flags`, `/api/admin/stats`, `/api/admin/export`, etc.) exist and are admin-gated but are not rendered by these pages. This is a UI-only implementation of backend behavior and should be completed or clearly labeled.

#### AB-09 — Execution Center covers task runs only
`initExecutionCenter()` reads `/api/tasks/recent` and `/api/tasks/{id}`. Persisted workflow runs (created by `/api/workflows/{id}/runs`) are never listed or inspected in the UI. There is no unified run model, cancel/retry, event streaming, artifacts, or token/cost accounting.

#### AB-10 — Workflow engine is minimal and not a builder
Graphs are ordered node lists with `depends_on`; validation rejects unknown/disabled installations and cycles; execution is strictly sequential. There is no parallel branch execution, conditional routing, retries, approvals, or a visual editor. The UI builds a single ordered chain from a multi-select.

#### AB-11 — Integrations lifecycle is missing
There is no `integrations` table, `/api/integrations` route, or connect/test/status/disconnect flow. Per-user API keys exist, but there is no verified link from a stored key to provider execution, and the custom encryption key is co-located with ciphertext in `platform_meta`.

#### AB-12 — Knowledge retrieval is lexical, not semantic
Retrieval uses `app/knowledge/retrieval.TfidfIndex` (TF-IDF + cosine). There is no embedding index, URL ingestion, durable ingestion job state, reindex lifecycle, or agent-level knowledge attachment beyond explicit document IDs. Citations exist for retrieved chunks.

#### AB-13 — Duplicate legacy implementations remain
`AuthManager` (`app/core/auth.py`) is still constructed in `app/services.py` but unused by routes (`PlatformStore` is canonical). `ScheduledRunManager` (`app/core/scheduled_runs.py`) is still constructed and used only by admin export/import, while `/api/scheduled-runs` returns 410 in favor of `/api/schedules`. These should be removed or explicitly quarantined to avoid future data divergence.

#### AB-14 — API contracts are unversioned and overlapping
160 routes, 136 under unversioned `/api/`. Aliases/overlaps include `/marketplace` + `/agent-marketplace`, register/signup, `/api/audit-log` + `/api/audit`, and multiple settings/saved-task families. Response shapes vary (some `{"x": [...]}`, some raw lists/models). API docs in `docs/API_SPECIFICATION.md` describe a target contract that is only partially implemented (notably `/api/integrations`).

#### AB-15 — Product language overstates current capability
“Agent”, “verified”, “trust”, and “workflow” appear in UI copy and metrics with broader meaning than the implementation. Trust is historical request/probe reliability, not factual correctness; runtime “agents” are placeholder handlers; public workflows are prompt templates. User-facing copy should state these limits until the capabilities exist.

### P2 — cleanup and consistency

- `frontend-preview/` is a design-only mock; keep it clearly separated from the backend-wired UI.
- Dead/stale artifacts in repo root: `fix_*.py`, `inspect_db.py`, `pytest_*.log`, `test_results.log`.
- `knowledge-center.js` is truncated and not loaded by `index.html`; either finish and wire it or remove it.
- `app/discovery/_legacy.py`, `app/agents/auditor_stub.py`, `app/agents/mapper_stub.py` are legacy/alternate paths and should be confirmed unused or removed.
- Local MCP adapter advertises empty input properties even though providers have schemas.
- A2A exposes the 8 placeholder runtime agents rather than marketplace/installation agents.

---

## Test and tooling baseline (exact)

| Check | Result |
|---|---|
| `python -m compileall -q app` | **Pass** |
| `python -m pytest -q` (Python 3.11.9, pytest 9.0.3) | **855 passed, 27 failed, 1 skipped** (883 collected) |
| Targeted platform/auth/API/document/schedule suites | 3 failures (subset of the 27: title, 8-agent expectation, admin override) |
| `python -m ruff check app src tests run.py` | **115 errors** (92 E501, 6 E402, 3 F402, 3 B904, 3 I001, 2 B011, 2 B017, 1 F401, 1 B007, 1 F841, 1 B905) |
| `node --check app.js / platform.js / utils.js` | **Pass** |
| `node --check app/web/static/knowledge-center.js` | **Fail** — `SyntaxError: Unexpected end of input` (line 216) |
| Bundle budget (`scripts/check_bundle_budget.py`) | **Fail** — JS raw 305,472 > 300,000; gzip 70,472 > 65,000; `app.js` 225,003 > 210,000 |

The 27 failures split as **19 admin-authorization contract drift + 3 route/response drift + 5 real regressions/gaps**. None of these were fixed during this audit.

---

## Documentation drift

- **`docs/CURRENT_STATE_AUDIT.md` (this file, previous version):** claimed the follow-up focused suites passed and that agent/workflow work was complete enough to describe as implemented. The full suite actually has 27 failures, and several capabilities are partial. Corrected here.
- **`docs/IMPLEMENTATION_ROADMAP.md`:** marks Phases 2 (persistent domain), 3 (agent lifecycle), 4 (bounded execution), 5 (workflow engine), and 8 (execution center) as **“Not started”**, while the working tree has partial implementations of all five. Phase 0 is still “In progress”. The roadmap should be re-baselined to “partial/needs hardening” before planning new work.
- **`docs/API_SPECIFICATION.md`:** describes target contracts (including integrations and richer run/agent APIs) that are not all implemented. It should be labeled target-state or trimmed to implemented endpoints.
- **`docs/DATABASE_SCHEMA.md`:** describes a target schema; actual persistence is additive SQLite tables (`users`, `sessions`, `workspaces`, `memberships`, `favorites`, `saved_tasks`, `workflows`, `shares`, `settings`, `audit_log`, `task_feedback`, `notifications`, `feature_flags`, `webhooks`, `scheduled_runs`, `provider_overrides`, `api_keys`, `schema_migrations`, `agents`, `agent_versions`, `agent_installations`, `workflow_definitions`, `workflow_versions`, `workflow_runs`, plus `trust_state`/trace/document stores).
- **`docs/PRODUCT_ARCHITECTURE.md` / `PRODUCT_REQUIREMENTS.md` / `UI_DESIGN_SYSTEM.md`:** useful target documents, but they describe the intended unified workspace, not current UI coverage. `frontend-preview/` is a mock and is not the product UI.
- **`docs/IMPLEMENTATION_ROADMAP.md` Phase status** should not be treated as authoritative until it reflects the current tree.

---

## Architecture and implementation inventory

### Application and runtime
- **Web/API entry:** `app/main.py` — 160 routes, middleware (guest identity, admin gate, account-data sign-in gate, CSRF, rate limit, metrics), HTML pages, and `include`-style registration of discovery/A2A/ontology routers.
- **Service assembly:** `app/services.py` wires planner, Client, providers, ontology/graph, Auditor bridge, trust/breakers, tracing, MCP, scheduling, platform, discovery, and the legacy in-memory `AgentRegistry`.
- **Task runtime:** `app/agents/client.py` + `app/agents/planner.py` target `ToolSpec`/provider calls; document answering requires explicit sources.
- **Provider catalogue:** `app/data/tools.json` (82 tools), `app/providers/*`, `ProviderRegistry`.
- **Knowledge/Auditor:** `src/agent_bazaar` (ontology, graph, vectors, Mapper) and `src/agent_bazaar_auditor` (claims, probes, drift, trust, evaluation).
- **MCP/A2A:** `app/mcp`, `app/a2a`, `app/routers/a2a.py`; A2A currently resolves to placeholder runtime agents.

### Data and runtime state
- SQLite via `app/core/db.py` (WAL). Separate stores for platform, traces, documents, trust, cache, schedules, and legacy auth.
- Provider specs, ontology data, fixtures, seeded specs, and pricing overrides are repository files.
- In-memory: provider registry, legacy agent registry, breakers, job manager. Background scheduling is in-process.

### Frontend
- `app/web/templates/index.html` — shared shell and page sections (dashboard, marketplace/API catalogue, agent marketplace, my agents, workflows, runs, monitor, Trust Center, documents, docs, help, settings, analytics, admin).
- `app/web/static/app.js` — task submission, marketplace, agents, workflows, execution center, documents, monitor, Trust Center, discovery.
- `app/web/static/platform.js` — account/workspace/favorites/settings/saved items (targets IDs missing from Settings).
- `styles.css`, `premium.css`, `platform.css` overlap. No compiled framework; `package.json` is test tooling (Vitest).

---

## Code and data that should be preserved

1. Client/Planner + typed provider contracts and fallback/circuit-breaker behavior.
2. Ontology/knowledge-graph/Mapper stack and the NVIDIA-only ontology gate.
3. Auditor claim/probe/drift/trust code, fixtures, and evaluation harness.
4. Provider registry, MCP adapters, discovery pipeline (after fixing runtime integration).
5. Owner-scoped tracing, document privacy controls, and the new agent/workflow persistence.
6. The service catalogue UI and execution-inspection pieces (after they are made consistent with the finalized contracts).

---

## Recommended next steps (approval required before any code change)

Phase 1 should be **stabilization and security**, not new features:

1. **Fix AB-03** (install authorization) with a regression test.
2. **Re-baseline tests to the hardened contracts** (admin auth, `/api/agents` vs `runtime_agents`, renamed API catalogue title), or adjust code only where behavior is wrong — decide per test, do not blanket-edit.
3. **Fix the 5 real regressions**: discovery runtime registration, bundle budget (split/defer JS), document-selection demo path, and baseline evaluation.
4. **Make CI green**: resolve the 115 ruff errors (start with auto-fixable imports and E501), and decide the fate of `knowledge-center.js`.
5. **Establish one real Alembic baseline** matching the current additive schema and retire the no-op revision.
6. **Document decisions**: update `IMPLEMENTATION_ROADMAP.md` phase states and label API/schema docs as target vs implemented.

After Phase 1 is green, Phase 2 can deliver one honest vertical slice: agent definition → published version → install → configured knowledge/tools → persisted run → Execution Center detail. Integrations, semantic knowledge, and richer workflow execution should follow only after that slice is real end-to-end.

---

## Audit limits

- This is a code-path, schema, and test-baseline inspection — not a runtime security/penetration test.
- Findings describe the current dirty working tree, not clean `HEAD` or production.
- Live-provider correctness, external credential use, SSRF/network safety, deployment scaling, and production secret handling require dedicated verification.
- No application code or tests were modified during this audit; only this document was updated.
