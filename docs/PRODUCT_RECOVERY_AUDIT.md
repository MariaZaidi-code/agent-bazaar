# AgentBazaar Product Recovery Audit (Gate 0)

Date: 2026-12-13 · Branch `main` · Server: `uvicorn app.main:app` on `127.0.0.1:8000`
Method: evidence-only. Every status below is backed by a browser run, an API call, or a test
execution recorded in this repository or in `C:\Users\Go\AppData\Local\Temp\opencode\qa-browser\`.
Nothing is marked WORKING because a page merely rendered or an endpoint returned HTTP 200.

---

## 1. Architecture map

| Layer | Location | Role |
|---|---|---|
| HTTP app | `app/main.py` | FastAPI routes: page routes (SPA shell) + `/api/*` JSON API + SSE `/api/events` |
| Services | `app/services.py` | Composition root: registries, providers, knowledge, scheduler, LLM, auditor bridge |
| Platform DB | `app/platform.py` + `data/runtime/platform.db` | Users, workspaces, agents, installations, workflows (`workflow_definitions`/`workflow_versions`/`workflow_runs`), schedules, keys, audit |
| Execution | `app/execution.py`, `app/workflow_nodes.py` | Task lifecycle, DAG node execution, `$node.path` reference resolution, retries/approvals |
| Providers/tools | `app/providers/*`, `app/tools.py`, `app/openapi_specs.py` | 160 tools, OpenAPI discovery, SQL/document/HTTP providers, honest fixture/cached/live provenance |
| A2A | `app/a2a.py` (broker), SSE events | Real message pairs sender→recipient, persisted task/handoff/result messages |
| Ontology | `src/agent_bazaar_auditor/*` | Capability selection, workflow compatibility, SHACL governance, NVIDIA proposal pipeline (internal only) |
| LLM | `app/core/llm.py`, `app/config.py` | OpenAI-compatible client, Groq preset, retries/token floor; `GROQ_API_KEY` bridged server-side only |
| Frontend SPA | `app/web/templates/index.html`, `app/web/static/agentbazaar/{app.js,pages.css,styles.css,design.css}` | Vanilla JS SPA, client routing (`PAGE_PATHS`/`routeFromPath`), Jinja shell |
| Tests | `tests/` (pytest, incl. `test_visual.py` at `DIFF_LIMIT=0.006`), `frontend/` (Vitest) | Regression + visual baselines + bundle budget gate `scripts/check_bundle_budget.py` |

## 2. Page inventory (original = current baseline)

Server-rendered SPA shell routes (all verified HTTP 200 this session):

| Nav group | Page id (client) | Server path | Nav label |
|---|---|---|---|
| Workspace | dashboard | `/dashboard` | Dashboard |
| Workspace | my-agents | `/my-agents` (alias `/agents`) | My Agents |
| Workspace | marketplace | `/agent-marketplace` (aliases `/marketplace`, `/marketplace/compare`) | Agent Marketplace |
| Workspace | skills | `/skills` | Skills Marketplace |
| Workspace | workflows | `/workflows` | Workflow Studio (FROZEN) |
| Integrations | providers | `/providers` (+`/providers/{id}`) | API Marketplace |
| Integrations | provider-catalog | `/provider-catalog` | Provider Catalog |
| Integrations | tool-catalog | `/tool-catalog` | Tool Catalog |
| Integrations | registries | `/external-registries` | External Registries |
| Knowledge | documents | `/documents` | Documents & Knowledge |
| Knowledge | rag | `/rag` | RAG Workspace |
| Operations | executions | `/executions` (+`/executions/{id}`) | Execution Center |
| Operations | collaboration | `/collaboration` | Live Agent Collaboration |
| Operations | schedules | `/schedules` | Schedules |
| Operations | monitoring | `/monitoring` (alias `/monitor`) | Monitoring |
| Operations | analytics | `/analytics` | Analytics |
| Governance | trust | `/trust` (alias `/library`) | Trust Center |
| Governance | evaluations | `/evaluations` | Evaluations |
| Governance | audit | `/audit` | Audit Logs |
| Administration | settings | `/settings` | Settings & Admin |
| Administration | admin | `/admin` | Administration |
| Administration | api-keys | `/api-keys` | API Keys |
| Non-nav | workflow-runs | `/workflow-runs` (+`/workflow-runs/{id}`) | Workflow Runs |
| Non-nav | approvals | `/approvals` | Human approvals |
| Non-nav | help / docs | `/help`, `/docs` | Help / Documentation |
| Internal | ontology | `/ontology` (aliases `/knowledge-graph`, `/ontology-governance`) | hidden from sidebar per design |
| Detail | agentDetail / providerDetail / executionDetail / workflowRunDetail | `/agents/{id}`, `/providers/{id}`, `/executions/{id}`, `/workflow-runs/{id}` | — |
| Utility | notfound | client-side only | — |

Inventory counts: 23 sidebar items, 4 detail routes, 3 utility/internal destinations, 1 share page (`/share/{token}`).

## 3. Functionality matrix

Statuses: WORKING · PARTIALLY WORKING · BROKEN · NOT IMPLEMENTED · BLOCKED.

### 3.1 Core journeys

| # | Feature | Status | Evidence |
|---|---|---|---|
| 1 | Groq/LLM integration | **WORKING** | `/api/health` → `llm_enabled:true, llm_provider:"groq", llm_model:"qwen/qwen3.8-27b"`; direct live JSON completions succeeded; `self_reflection.llm_review` present in task traces; key never exposed (server-side bridge in `app/config.py`) |
| 2 | NL request execution | **WORKING** | Probes this session: CSV transform → completed 0.1 s; document summary → real document content; SQL question → real 4-row result; joke/haiku → honest `failed` with "closest capability … not executed" + registry list (no fake execution) |
| 3 | Agent creation lifecycle | **WORKING** | Report Generator created with Groq-generated config, tested, published, installed (`agent_84ff5b8a622a6f9a`, `inst_8fe24f4db72dc5e7`); 25 persisted run messages |
| 4 | Marketplace install → My Agents | **WORKING** | Install journey verified (install panel → confirm → configure/validate/test handoff); 4 installations render on dashboard/My Agents |
| 5 | DAG workflow execution | **WORKING** | `wfg_2b8a840d13f54b1e` run `wrun_1eac9a93c018c3ce` completed; upstream `$n2.answer`/`$n3.answer` verified inside downstream `input.task`; persisted messages n2=9, n3=9, n4=25; run detail shows final answer + 5 steps |
| 6 | A2A collaboration | **WORKING** | Coordinator run persisted 6 task/handoff/result messages; dashboard graph edges exactly matched API message pairs (`MATCH: True`); replay packets 4 |
| 7 | Dashboard request lifecycle | **WORKING** | Browser: hero/composer render, submit → `.dash-answer` in ~1 s, SSE reconnect recovers missed tasks, external task followed live, idle account shows 0 edges (IDLE mode), no page errors, no ≥400 |
| 8 | Documents upload/index | **WORKING** | Upload → index → retrieve verified; dropzone clipping fixed (D-12, Gate 3) |
| 9 | RAG grounded answers | **WORKING** | Chat + citations verified; known limitation: multi-document attribution (D-09) |
| 10 | Ontology governance | **WORKING** | Internal only (214 concepts, `/ontology` renders; sidebar entry removed per design); capability selection/compatibility tests pass |
| 11 | Schedules | **WORKING** | `tests/test_scheduled_runs.py`: create, list, pause/resume, run-now, delete, workflow-bound runs |
| 12 | API keys | **WORKING** | `tests/test_platform.py`, `tests/test_settings_admin.py`: create/list/delete; values never returned after storage |
| 13 | Trust/auditor | **WORKING** | `tests/test_auditor_bridge.py`: verify/monitor/trust endpoints incl. honest failure for unaudited tool |
| 14 | Evaluations | **WORKING** | Six suites run from UI (`eval-run`), `/api/evaluations` 200; groundedness scoring added (D-11 fixed, Gate 6): deterministic claim-evidence scorer + card/column/method disclosure |
| 15 | Analytics / Audit | **WORKING** | `tests/test_analytics_page.py`, `/api/audit` covered in `test_platform.py`/`test_external_agents.py` |
| 16 | Workflow delete | **WORKING (fixed this session)** | Was BROKEN (404 → 500): `remove_workflow` targeted legacy `workflows` table, then hit FK `workflow_runs→workflow_versions`. Fixed + `test_graph_workflow_can_be_deleted`; API now returns 200 and the row disappears |
| 17 | CSP style policy | **WORKING (fixed this session)** | 4 inline `style=""` attributes in `app.js` caused console CSP violations → replaced with `.preline` class; `app.js` style-attr count now 0 |

### 3.2 Partially working / blocked

| # | Feature | Status | Gap |
|---|---|---|---|
| 18 | API Marketplace credentialed journeys | **BLOCKED** | No real secrets supplied; keyless public provider execution verified in earlier sessions |
| 19 | External A2A registry success path | **BLOCKED** | No verified external endpoint (registration/probe logic covered by `tests/test_external_agents.py`) |
| 20 | NVIDIA live proposal→promotion | **BLOCKED** | Requires `AB_NVIDIA_ONTOLOGY_URL` + admin config (generate refused 503 without it) |
| 21 | Gateway worker online states | **BLOCKED** | 0/0 external workers connected |
| 22 | Provider Catalog / Tool Catalog / Skills pages | **PARTIALLY WORKING** | Render + data verified in Gate 0 pass; per-page interaction verification and consolidation decision scheduled Gates 5–6 |
| 23 | Monitoring / Settings / Administration / Approvals / Help / Docs | **PARTIALLY WORKING** | Render + payload verified; interaction verification scheduled Gate 6 |
| 24 | NL planning recovery path | **PARTIALLY WORKING** | Honest failure works (no fake execution), but the recovery guidance for unrelated requests should be more actionable (R-06, Gate 1) |

### 3.3 Known limitations (carried forward, not regressions)

D-01 coordinator `llm_review` shows `None` (coordinator path skips reflection, minor) ·
D-02 transient `/messages` 404 during live follow (panel-handled) ·
D-03 discovery chips ranking (D19) ·
D-04 gibberish-topic relevance (D21) ·
D-05 RAG multi-doc attribution (D22) ·
D-06 no member-management UI ·
D-07 no workflow templates gallery.

## 4. Reproduced defects (this session)

### R-01 · Workflow Delete button fails — **FIXED**
1. *Problem:* Studio/workflow-runs "Delete" always fails.
2. *Repro:* `DELETE /api/workflows/{graph_workflow_id}` → 404; after first fix attempt → 500 `FOREIGN KEY constraint failed`.
3. *Frontend:* `app.js` `wf-delete` action → `#api/workflows/{id}`. 4. *Backend:* `platform.remove_workflow`.
5. *Root cause:* delete targeted legacy `workflows` table; graph workflows live in `workflow_definitions`; `workflow_runs.version_id` FK blocks version deletion.
6. *Fix:* delete runs → versions → definitions in one transaction (`app/platform.py`).
7. *Verify:* API 200 + row gone + `tests/test_workflow_nodes.py::test_graph_workflow_can_be_deleted`.

### R-02 · CSP violations from inline style attributes — **FIXED**
1. *Problem:* console errors "Applying inline style violates the following CSP directive".
2. *Repro:* load any page rendering the answer panel (`<p style="white-space:pre-line">`, ×4).
3. *Frontend:* `app.js`. 4. *Backend:* CSP header (unchanged, `script-src 'self'` etc.).
5. *Root cause:* style attributes forbidden by `style-src` policy.
6. *Fix:* `.preline` class in `pages.css`. 7. *Verify:* `grep style=" app.js` → 0; console clean in Gate 0 browser pass.

### R-03 · Dashboard perceived broken after Groq — **FIXED (earlier this session)**
1. *Problem:* dashboard appeared hung; showed "Groq · model" / "LLM offline" labels.
2. *Repro:* research task ~9 s, weather ~20 s (sync auditor LLM call per claim).
3–5. *Frontend:* composer LLM selector + agent-row provider text. *Backend:* `services.py` wrapped async client in sync `LLMJudgement`.
6. *Fix:* sync judge only for sync clients (`hasattr(llm, "complete_json")`); all provider/model text removed from dashboard; QA workflow renamed.
7. *Verify:* API timings 0.1–0.3 s; browser scan `hasGroq/hasModel/hasLlmOffline = false`; screenshot `qa-browser\pres3\dashboard-fixed-no-groq.png`.

### R-04 · Typed URL `/registries` returns raw 404 JSON — **FIXED (G5-4)**
Nav uses `/external-registries` (correct); a manually typed `/registries` now renders the same shell via an alias route in `main.py` (HTTP 200) plus a client-router `exact` entry. Verified at Gate 5.

### R-05 · Unrelated-request recovery path weak — **OPEN (Gate 1)**
Joke/haiku requests fail honestly but the message can be more actionable (what the user *can* do next). Planned: recovery section with concrete next steps (connect a capability, open marketplace, rephrase with data). Must not pretend an unrelated capability is valid.

## 5. CSS debt report

| File | Lines | `!important` | Bytes | Notes |
|---|---|---|---|---|
| `pages.css` | 1,079 | **614** | 85,241 | Accumulated per-page direction blocks; redesign target (replace as pages migrate) |
| `styles.css` | 77 | 2 | 27,585 | Global primitives — becomes token source |
| `design.css` | 257 | 3 | 20,269 | Shared component layer — extends to full system |
| Total CSS | 1,413 | 619 | 133,095 | Budget gate: 210,635 B raw / 36,755 B gzip — **OK** |

Frozen blocks inside `pages.css` (pres dashboard layer + Workflow Studio) must not be edited during redesign.
JS: `app.js` only (0 inline style attrs, `node --check` clean; bundle 232,504 B raw / 60,600 B gzip — OK).

## 6. Test baseline (Gate 0)

| Suite | Result |
|---|---|
| pytest full run (111 files) | Last completed run on pre-fix code: **110 passed / 1 failed** (old ontology-nav assertion, since fixed); final counts sealed at Gate 7 on final code |
| Targeted since fixes | `test_workflow_nodes` (17) + `test_premium_shell` + `test_groq_config` + `test_llm_judge_groq` + `test_auditor_bridge` — all pass |
| Vitest (frontend) | 12 files / **155 tests passed** |
| `scripts/check_bundle_budget.py` | **OK** (CSS 210,635/36,755 gz; JS 232,504/60,600 gz) |
| `tests/test_visual.py` (`DIFF_LIMIT=0.006`) | Passed after dashboard baseline refresh (frozen pages unchanged) |
| Browser Gate 0 pass | **27/27 pages** load; 0 pageerrors; 0 ≥400 responses (valid paths); 0 horizontal overflow @1440×900 — evidence `qa-browser\gate0-pages.json` |

## 7. Prioritized backlog (maps to recovery gates)

| ID | Pri | Item | Gate |
|---|---|---|---|
| B-01 | P0 | Seal full pytest counts on final code | 7 |
| B-02 | P0 | NL planning recovery messaging (R-05) | 1 |
| B-03 | P0 | Prove one complete journey end-to-end (A: create→execute) | 1 |
| B-04 | P1 | Design tokens + shared components + SVG icon sprite | 2 |
| B-05 | P1 | Redesign Marketplace, My Agents, Agent Creation, Documents, RAG | 3 |
| B-06 | P1 | Redesign Execution Center, Collaboration, Schedules (+detail pages) | 4 |
| B-07 | P1 | API Marketplace detail redesign + catalogue consolidation (Provider/Tool/Skills/Registries) | 5 |
| B-08 | P2 | Trust/Evaluations/Monitoring/Analytics/Audit/Settings/Keys/Admin distinct hierarchies | 6 |
| B-09 | P2 | **DONE** — `/registries` alias (R-04, G5-4), dropzone clipping (D-12, G3-4), groundedness scoring (D-11, G6-2) | 3–6 |
| B-10 | P2 | Navigation consolidation (KEEP/MERGE/REMOVE/FIX) | 5–6 |
| B-11 | P1 | Full browser + regression pass, journeys A–F, evidence pack | 7 |

## 8. Constraints carried into every gate

- Dashboard and Workflow Studio markup/styling/behavior are **frozen** (visual reference only).
- No React/framework rewrite; FastAPI + Jinja2 + vanilla JS + SQLite preserved.
- No mock data, fake activity, fabricated results, hardcoded provider health.
- CSP: no inline `style` attributes (use classes, SVG presentation attributes, CSSOM `hydrate()`).
- Immutable gates: `scripts/check_bundle_budget.py` unmodified; `DIFF_LIMIT=0.006` unmodified.
- Secrets server-side only; never in frontend, logs, screenshots, or git.
- No destructive git operations; no commit/push without explicit permission.
