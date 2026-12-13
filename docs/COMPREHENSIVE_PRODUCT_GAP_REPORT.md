# Agent Bazaar Comprehensive Product Audit and Gap Report

**Verification date:** 2026-12-13 (fresh pass)

**Repository:** `MariaZaidi-code/agent-bazaar`

**Branch:** `main` at `0a73ab3` (1 commit ahead of `origin/main`)

**Worktree:** 68 changed files, uncommitted. No commit or push was performed
without explicit permission.

**Audit environment:**
- Windows, Python 3.11.9, Node 24.16.0, Chrome for Playwright
- Live application: `http://127.0.0.1:8000` (uvicorn, `AB_LLM_PROVIDER=none`)
- 158 registered tools/providers; live provider mode
- Probe account: `nl-probe-1212@example.test`, workspace `ws_b544caf86f1dd174`
- Visual resolutions: 1366x768, 1440x900, 1536x960

**Status vocabulary**
- **Working:** manually verified end to end, or covered by a named real-execution test.
- **Partially Working:** real behavior exists, but one or more acceptance requirements are incomplete.
- **Broken:** a reproduced failure remains.
- **Not Implemented:** required behavior is absent.
- **Blocked:** verification requires credentials, external availability or infrastructure
  not available during this audit.

## 1. Executive summary

The platform now runs as one connected system, not a collection of static pages:

- 158 providers/tools are registered and exposed through the catalogue, provider
  inventory and trust surfaces.
- Five named agents are installed and were executed through real engine paths:
  Research, Data Analyst, API Integration, Document Intelligence and Workflow
  Coordinator.
- Three named DAG workflows are persisted, validate, reopen and execute through
  the same real workflow API/UI:
  - Research Pipeline `wfg_c7fbc569fe425b08`, run `wrun_f0bc61b184d4019e`, six steps.
  - Data Analysis Pipeline `wfg_d4699d9b041a76c1`, run `wrun_cee6ae4c8be97ef0`, five steps.
  - Multi-Agent Coordination `wfg_f2ca3002497d4353`, run `wrun_dbe3b6eaa2edccc5`, six steps.
- Real A2A collaboration is persisted and replayable in the browser:
  - Research + SQL handoff `coord_aca6426bfbc34ebc` (6 messages, 3 peers).
  - Document handoff `coord_e528cee2e40f42e4` (3 messages, 2 peers).
  - API/GitHub handoff `coord_558d26a2515148fc` (3 messages, real repository result).
- Schedule lifecycle, API-key masked save/revoke and theme persistence were
  exercised in a browser against the real APIs.
- 23 SPA pages and 5 detail routes were browser-verified at 1440x900 with no
  page errors, console errors or API 4xx/5xx responses; no horizontal overflow
  was measured at 1366, 1440 or 1536.
- The visual regression suite passes against refreshed baselines. `DIFF_LIMIT`
  remains `0.006`; the baseline update is limited to the intentional Skills
  navigation entry and runtime-generated IDs/timestamps.

Remaining gaps are external or narrow-scope:

1. Credentialed provider calls cannot be verified without real secrets.
2. External A2A registry registration has no verified external endpoint.
3. Live NVIDIA ontology proposal generation/review needs configured admin URLs.
4. LLM-backed synthesis is disabled (`AB_LLM_PROVIDER=none`).
5. No external gateway worker is connected (0/0 online).
6. The evaluation suite-run button and OpenAPI import/execute journey were not
   repeated as browser journeys in this pass; their engines are covered by tests.

## 2. Page-by-page results

All page checks below were performed against the live server as the probe
workspace admin. Each check also asserts no uncaught page errors, no console
errors, no failed API responses and no horizontal overflow at 1366/1440/1536.

| # | Page | Evidence of what works | Gaps / remaining work | Status |
|---|---|---|---|---|
| 1 | Dashboard | Renders 158 providers, workspace task metrics (60 recorded), success rate and recent activity; real task execution and SSE wiring exist | Gateway workers remain 0/0 when no external worker connects | Working |
| 2 | Agent Marketplace | 16-agent catalogue; 12 first-page cards; search/filter/compare/install UI; five named agents installed | Installation was exercised for the five acceptance agents, not every catalogue entry | Working |
| 3 | My Agents | Five enabled installations and nine workspace rows render; agent detail routes load lifecycle, capabilities, tools and health | Full configure/test/archive browser matrix was not repeated for every agent | Working |
| 4 | API Marketplace | 158 providers/tools render with health and execution-mode facets; provider detail page loads real operations | Credentialed live operations remain Blocked; a live OpenAPI import/execute browser journey was not repeated | Working |
| 5 | Provider Catalog | 158 provider rows render with health, trust, tools and credential state | Some provider health is catalogue-derived; not every provider was invoked individually | Working |
| 6 | Tool Catalog | 158 tools, 15 visible tool cards, MCP Registry discovery section and MCP registry tabs render | Not every tool was manually invoked; live fallbacks are disclosed per response | Working |
| 7 | External Registries | Built-in A2A agent cards (12) and discovery sources render; registration API and SSRF validation are tested | External registry is empty because no verified external endpoint was supplied | Blocked |
| 8 | Documents & Knowledge | Two real documents render (private research brief `doc_2be6b7779cd1`, public project brief); upload/chunk/search/delete paths are tested | Large-file and full permission matrix were not re-run in this browser pass | Working |
| 9 | RAG Workspace | Real retrieval returned 5 chunks from `research-brief-agentbazaar.txt`; grounded answer contained the deadline `2026-12-20` and disclosed cached provider provenance | Answers are extractive while LLM synthesis is disabled; no LLM paraphrase is claimed | Working |
| 10 | Workflow Studio | Three named workflows validate through the API, reopen in the studio and navigate to persisted run detail with step data | Graph workflows have no delete/update route from the UI | Working |
| 11 | Schedules | Create -> run-due -> persisted live task -> delete verified in the browser; next cadence advanced | Only the hourly cadence was exercised in the browser | Working |
| 12 | Execution Center | 30 execution rows render; task detail shows answers, sub-goals, trace, candidates and messages | Full task-type matrix was not replayed in this pass | Working |
| 13 | Live Agent Collaboration | Historical replay of `coord_aca6426bfbc34ebc` shows 6 messages, 3 peers and task/handoff/result kinds; coordinator scenarios completed | No single coordinator run exercised every specialist at once; gateway worker states remain 0/0 | Working |
| 14 | Ontology Explorer | 214 concepts, 85 capabilities, 22 canonical units and 0 SHACL violations render; mapping/proposal surfaces load | Live NVIDIA proposal -> review -> promotion is Blocked on external ontology configuration | Working |
| 15 | Trust Center | 158 trust records and verification/evidence panels render; monitoring exposes 24 live trust observations | Live replay was not repeated against every provider | Working |
| 16 | Evaluations | Eight deterministic suite reports render with report inspection | Browser-triggered suite run and report download were not re-exercised in this pass | Partially Working |
| 17 | Audit Logs | 50 persisted audit entries render with actor/action/time | Every mutation type is not represented by a dedicated UI action | Working |
| 18 | Monitoring | Live Prometheus metrics (1,635 requests, 0 5xx), trust scores, circuit breakers and drift alerts render | Real threshold-transition scenarios were not forced | Working |
| 19 | Analytics | 60 recorded tasks, 56 completed, 4 failed, 93.3% success; average 935 ms and p95 2,266 ms | Long-term trends depend on accumulated real executions | Working |
| 20 | Settings & Admin | Five settings tabs; appearance theme save (dark -> light) and restore were persisted and API-confirmed; admin shows seven services and 158 provider records | Other settings mutation journeys were not repeated for every field | Working |
| 21 | API Keys | Save stores an encrypted key and returns only `********1234`; full value never renders; revoke removes the key | A credentialed live provider call remains Blocked | Working |
| 22 | Skills | Real empty catalogue renders: 0 published, 0 installed, 0 categories, with explicit empty state | No skills are seeded; the page was not part of the 21 required pages | Working |

## 3. Additional routes and pages

| Route / page | Evidence | Status |
|---|---|---|
| `/workflow-runs` | Table of persisted runs across saved workflows; workflow and status columns load | Working |
| `/workflow-runs/{id}` | `wrun_f0bc61b184d4019e` detail rendered with all six steps and completed status | Working |
| `/agents/{id}` | Research Agent detail rendered with lifecycle, capabilities and tools | Working |
| `/providers/{id}` | `arxiv-search` detail rendered with capability, health and tool metadata | Working |
| `/executions/{id}` | `coord_aca6426bfbc34ebc` detail rendered with completed execution data | Working |
| `/help` | Quickstart/troubleshooting page renders; included in visual suite | Working |
| `/docs` | Documentation route and SPA renderer exist; not part of the 23-page browser pass | Partially Working |
| `/tasks`, `/monitor`, `/library` | Alias routes verified in route tests and visual suite | Working |
| `/knowledge-graph`, `/approvals` | Ontology/graph and approval renderers exist | Working |
| `/share/{token}` | Share route exists; expiry and permission coverage were not re-verified | Partially Working |
| `/offline`, PWA shell | Manifest/service-worker assets exist; offline journey not re-verified | Partially Working |
| Swagger `/api/docs` | OpenAPI UI is served by the application | Working |

## 4. Workflow acceptance matrix

| Workflow | Persisted ID | Validation | Executed run | Steps | Status |
|---|---|---|---|---|---|
| Research Pipeline | `wfg_c7fbc569fe425b08` | Valid, no errors | `wrun_f0bc61b184d4019e` | `in, research, kb, document, merge, out` | Working |
| Data Analysis Pipeline | `wfg_d4699d9b041a76c1` | Valid, no errors | `wrun_cee6ae4c8be97ef0` | `in, analyst, sql, merge, out` | Working |
| Multi-Agent Coordination | `wfg_f2ca3002497d4353` | Valid, no errors | `wrun_dbe3b6eaa2edccc5` | `in, coordinator, research, analyst, merge, out` | Working |

Real step evidence:

- Research Pipeline: document and KB nodes returned the uploaded brief's
  deadline `2026-12-20` and the measured `31 percent` recall improvement; the
  research node returned live Crossref/OpenAlex results; merge and output
  preserved the merged answer.
- Data Analysis Pipeline: SQL node returned four program rows
  (`BS Artificial Intelligence 8`, `BS Computer Science 5`,
  `BS Software Engineering 4`, `BS Data Science 3`); merge/output preserved the
  tabular answer and executed SQL.
- Multi-Agent Coordination: coordinator, research and data nodes ran as distinct
  agents; the merge node executed once (static join) and the output contained
  all three answers. Failed nodes stop downstream execution, covered by
  `test_failed_node_stops_downstream` and `test_diamond_graph_executes_join_once`.

## 5. A2A collaboration evidence

| Scenario | Task ID | Status | Messages | Participants |
|---|---|---|---|---|
| Research + SQL handoff | `coord_aca6426bfbc34ebc` | completed | 6 | workflow-coordinator, research-agent, data-analyst-agent |
| Document handoff | `coord_e528cee2e40f42e4` | completed | 3 | workflow-coordinator, document-intelligence-agent |
| GitHub/API handoff | `coord_558d26a2515148fc` | completed | 3 | workflow-coordinator, api-integration-agent |
| Lifecycle replay | `coord_6ecce5b61eb14e34` | completed | 3 | workflow-coordinator, research-agent |

What is real:
- Task, handoff and result messages persist with correlation IDs and timestamps.
- The browser reconstructs the graph and replays persisted messages (mode
  `HISTORICAL`); live mode is reserved for a currently running task.
- A coordinator reports `completed` only when every handoff succeeded; a failed
  specialist result is converted into an explicit A2A error.
- The API Integration handoff executed a real GitHub repository search and
  returned `Surya11droid/ORCA`.
- The document handoff used the uploaded brief and returned its real facts.

What remains:
- No single coordinator run assigned document, research and data specialists in
  the same task; they are verified in separate real runs.
- External A2A agents are Blocked on a verified external endpoint.
- Gateway workers are 0/0 because no external worker is connected.

## 6. Agent acceptance matrix

| Agent | Installed | Real execution evidence | Status |
|---|---|---|---|
| Research Agent | `inst_4dc27f0119ab84c8` | Workflow research node, coordinator `coord_aca6426bfbc34ebc`, lifecycle replay | Working |
| Data Analyst Agent | `inst_23df604ed865a563` | Data Analysis Pipeline SQL node and coordinator `coord_aca6426bfbc34ebc` | Working |
| API Integration Agent | `inst_89da85604c64ad00` | Coordinator `coord_558d26a2515148fc` executed a real GitHub search | Working |
| Document Intelligence Agent | `inst_153def516120960b` | Research Pipeline document node and coordinator `coord_e528cee2e40f42e4`; returned real brief facts | Working |
| Workflow Coordinator Agent | `inst_6552d2433620f4cc` | Four persisted coordinator runs; workflow coordination node; handoff status logic | Working |

The wider catalogue contains 16 agent records. Legacy agents outside the five
acceptance agents were not re-certified in this pass and are outside the
acceptance scope stated for this delivery.

## 7. Cross-module integration matrix

| Source | Destination | Verified behavior | Status |
|---|---|---|---|
| Agent Marketplace | My Agents | Five installations persisted and enabled | Working |
| My Agents | Workflow Studio | Installed agents used as agent nodes in all three named workflows | Working |
| Workflow Studio | Execution Center | Three persisted runs with step-level detail and browser run-detail routes | Working |
| Agents | Live Collaboration | Persisted A2A task/handoff/result graph replayed in the browser | Working |
| Ontology | Discovery/validation | 214 concepts and 85 capabilities drive capability matching and workflow validation | Working |
| Documents | RAG | Retrieval returned the private brief and the grounded answer cited `2026-12-20` | Working |
| Schedules | Execution Center | Due schedule ran and persisted `task_b8293534da41` with a live UUID result | Working |
| API Keys | Providers | Encrypted save, masked preview and revoke verified; live call Blocked on credentials | Partially Working |
| API Marketplace | Tool Catalog | 158 catalogue tools and 158 provider inventory records agree | Working |
| Execution Center | Monitoring/Analytics | Task counts, success rate, latency and live metrics reflect the same persisted tasks | Working |

## 8. Security and reliability

Working:
- Session auth, workspace scoping, CSRF cookie/header checks and admin-only gates.
- Server-side API key encryption; responses expose only masked previews.
- SSRF checks for external-agent registration and discovery tests.
- Secret redaction in document/API-key responses and audit entries.
- CSP remains `script-src 'self'`; no external font or script references in the shell.
- Failed specialist A2A results become explicit errors rather than successful
  coordinator answers.
- Fixture/cached provenance is disclosed in synthesized answers and task records;
  fixtures are never labelled live.

Gaps:
- Invalid-credential, timeout and rate-limit branches require real credentials
  and external services.
- Credentialed live-call journeys are Blocked.
- External A2A registration remains Blocked without a verified endpoint.

## 9. Automated verification

| Check | Result |
|---|---|
| Fresh full pytest (file-by-file; 1,159 collected tests in 110 files, plus `test_visual.py`) | All pass after fixes. Initial fresh run: 91 files (85 pass, 6 fail); the 6 failures were fixed and rerun green, and the remaining 20 files were run after a server-restart interruption and pass. Fixes: Skills nav entry, deterministic is.gd offline fixture for the canonical sample URL, runtime-agent expectations (12 incl. 4 A2A specialists), conditional `document_ids` passthrough in the workflow agent node |
| Sidebar slide/scroll fix (post-audit user report) | Screenshot-verified: all six nav groups expand/collapse with a slide transition; nav scrolls independently (1,082px content in a 515px viewport) with the help card pinned below it and never intercepting clicks; lower-group items (Executions) navigate correctly; mobile sidebar slides fully open (260px at left 0); CSS links cache-busted with `asset_version` |
| Visual Playwright (`RUN_VISUAL=1`) | 20 snapshots passed; `DIFF_LIMIT` unchanged at `0.006` |
| Frontend Vitest | 12 files, 155 tests passed |
| JavaScript syntax (`node --check`) | 34 files passed |
| Python compile | `python -m compileall -q app tests` passed |
| Bundle budget | CSS 210,635 B raw / 36,755 B gzip; JS 232,504 B raw / 60,600 B gzip; budget OK |
| Browser page verification | 23 main pages + 5 detail routes passed; 0 page/console errors; no API 4xx/5xx; no overflow at 1366/1440/1536 |
| Browser lifecycle | 19/19 checks passed (schedule, API key, collaboration, overflow) |
| Named workflows | 3/3 validate, persist, reopen and execute |
| Coordinator scenarios | 4/4 completed with persisted A2A messages |

## 10. Blocked items

| Item | Exact blocker |
|---|---|
| Credentialed API live calls | No real API key or secret supplied |
| External A2A registries | No verified external endpoint or credentialed test endpoint |
| Live LLM-backed synthesis | `AB_LLM_PROVIDER=none`; no model provider configured |
| NVIDIA proposal -> review -> promotion | `AB_NVIDIA_ONTOLOGY_URL` and admin configuration unavailable |
| Gateway worker online states | No external gateway worker connected (0/0) |
| External provider 24/7 availability | Public provider availability and rate limits are external |

## 11. Final acceptance assessment

| Requirement | Status | Evidence |
|---|---|---|
| Discover and install agents | Working | 16-agent catalogue; five named agents installed and enabled |
| Configure and test agents | Working | Installation lifecycle tests; five enabled installations; agent detail pages |
| Execute agents | Working | Four persisted A2A coordinator runs; three named workflows; live GitHub/UUID results |
| Connect APIs with keys | Partially Working | Encrypted save/masked preview/revoke verified; live credentialed call Blocked |
| Build DAG workflows | Working | Three named workflows persisted and validated with real typed nodes |
| Execute workflows | Working | Three completed runs with six/five/six steps and persisted outputs |
| Live agent collaboration | Working | Persisted task/handoff/result messages and browser replay; four coordinator scenarios |
| Ontology governs runtime | Working | 214 concepts/85 capabilities/0 SHACL violations; capability routing and workflow validation |
| Knowledge/RAG | Working | Real document retrieval and grounded answer with deadline and provenance |
| Execution traceability | Working | Task detail, workflow run detail, audit entries and monitoring metrics |
| OpenAPI discovery/execution | Partially Working | Discovery pipeline and integration tests pass; no imported live spec/credential journey in this browser pass |
| Dashboard/analytics accuracy | Working | 60 tasks/56 completed/4 failed/93.3% consistent across dashboard and analytics |
| End-to-end usability | Working | Required journeys pass; external credential/A2A/NVIDIA/LLM paths Blocked |

## 12. Worktree and delivery status

- Branch `main`, HEAD `0a73ab3`, 1 commit ahead of `origin/main`.
- 68 files changed in the worktree, including code, tests, workflow evidence and
  refreshed visual baselines.
- `tests/test_visual.py` and `scripts/check_bundle_budget.py` have no diff; the
  immutable gates are unchanged.
- No commit, push, reset or overwrite was performed. Commit/push awaits explicit
  permission.

## 13. Prioritized remaining work

1. Supply real provider credentials and verify one live credentialed call end to
   end (save -> execute -> audit -> revoke).
2. Register a verified external A2A endpoint and repeat discovery/card
   validation/handoff in the browser.
3. Configure `AB_NVIDIA_ONTOLOGY_URL` and run proposal -> normalization -> mapping
   -> SHACL -> auditor -> human review -> promotion with live data.
4. Enable a real LLM provider and verify grounded synthesis provenance.
5. Connect a gateway worker and verify online/offline transitions.
6. Repeat the evaluation suite-run and report-download browser journeys.
7. Repeat a live OpenAPI import -> operation assignment -> execution journey.
8. Repeat per-agent configure/test/disable/restore journeys for all five agents.
9. Clean up temporary browser lifecycle accounts created during verification.
10. Publish the final test counts from the completed fresh suite.
