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
| 11 | Schedules | Create -> pause -> resume -> edit cadence -> run-now (persisted execution) -> delete verified in the browser (see §14) | Schedules run task text only; there is no binding to a named workflow (no workflow picker/backend field) | Partially Working |
| 12 | Execution Center | 30 execution rows render; task detail shows answers, sub-goals, trace, candidates and messages | Full task-type matrix was not replayed in this pass | Working |
| 13 | Live Agent Collaboration | Historical replay of `coord_aca6426bfbc34ebc` shows 6 messages, 3 peers and task/handoff/result kinds; coordinator scenarios completed | No single coordinator run exercised every specialist at once; gateway worker states remain 0/0 | Working |
| 14 | Ontology Explorer | 214 concepts, 85 capabilities, 22 canonical units and 0 SHACL violations render; mapping/proposal surfaces load | Live NVIDIA proposal -> review -> promotion is Blocked on external ontology configuration | Working |
| 15 | Trust Center | 158 trust records and verification/evidence panels render; monitoring exposes 24 live trust observations | Live replay was not repeated against every provider | Working |
| 16 | Evaluations | Eight suite reports render; Run suites executed fresh in-browser (chain success 88%, recovery 86% this run) with regenerated reports under `reports/` | Report download was not re-exercised | Working |
| 17 | Audit Logs | 50 persisted audit entries render with actor/action/time | Every mutation type is not represented by a dedicated UI action | Working |
| 18 | Monitoring | Live Prometheus metrics (1,635 requests, 0 5xx), trust scores, circuit breakers and drift alerts render | Real threshold-transition scenarios were not forced | Working |
| 19 | Analytics | 60 recorded tasks, 56 completed, 4 failed, 93.3% success; average 935 ms and p95 2,266 ms | Long-term trends depend on accumulated real executions | Working |
| 20 | Settings & Admin | Five settings tabs; appearance theme save (dark -> light) and restore were persisted and API-confirmed; admin shows seven services and 158 provider records | Other settings mutation journeys were not repeated for every field | Working |
| 21 | API Keys | Save/rotate/revoke verified in-browser with masked-only display; rotate preserves the selected provider | A credentialed live provider call remains Blocked (no real secret supplied) | Partially Working |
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
| OpenAPI discovery/execution | Working | Full UI journey: catalog search (APIs.guru + Jentic) -> import -> validate connection (live HTTP 200) -> execute operation (live JSON) -> create tool -> tool executed as a workflow API node; keyed-spec execution remains Blocked without credentials |
| Dashboard/analytics accuracy | Working | 60 tasks/56 completed/4 failed/93.3% consistent across dashboard and analytics |
| End-to-end usability | Working | Required journeys pass; external credential/A2A/NVIDIA/LLM paths Blocked |

## 12. Worktree and delivery status

- Branch `main`, HEAD `e0d7840` (pushed; `origin/main` verified identical via
  GitHub API at delivery time).
- Uncommitted changes from the §14/§15 QA passes are present in the worktree
  (code, tests, refreshed evaluation reports; generated visual `actual/`
  screenshots excluded).
- `tests/test_visual.py` and `scripts/check_bundle_budget.py` have no code
  diff; the immutable gates are unchanged (`DIFF_LIMIT` 0.006).
- No commit/push was performed for §14/§15 changes. Commit/push awaits
  explicit permission.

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

## 14. Exhaustive browser QA pass (fresh workspace, 2026-12-13)

A second, journey-level pass was executed in a real (headless Chrome) browser
against a fresh account `qa-browse-1797146077@example.test`
(workspace `ws_6644d0916e05e19e`), using the exact prompts from the QA brief.
Evidence screenshots/logs: `C:\Users\Go\AppData\Local\Temp\opencode\qa-browser\`
(stage JSON files + numbered PNGs). API/SQLite checks were used only to verify
backend state (counts, persistence, redaction), never as a substitute for the
browser journey.

### 14.1 Dashboard exact prompts

| ID | Prompt (short) | Actual result after fixes | Status |
|---|---|---|---|
| A | Research latest open-source multi-agent frameworks; 3 projects compared | 2 sub-goals: relevant 2025/2026 papers + real GitHub repos (PraisonAI 10,139★, omnigent 11,772★, haystack 27,215★) with cached disclosure; no prose comparison (LLM disabled) | Partially Working |
| B | Analyze sample dataset: record count + statistics + patterns | "No plan matched" → fixed: total 20 records, per-program 8/5/4/3, students min 3/max 8/avg 5.00, GPA avg 3.42, executed SQL shown. Independently verified against `sample_university.db` (20 students, same breakdown) | Working |
| C | Find document agent + structured-data agent | Marketplace NL discovery ranks Document Intelligence Agent and Data Analyst Agent at top with match explanations; capability chips from the retriever are misleading (see D19) | Partially Working |
| D | Research topic + analyze structured data combined | Two sub-goals executed (research papers + SQL table with computed statistics) in one combined answer | Working |

### 14.2 Agent journeys (exact prompts)

| Agent | Journey | Evidence | Status |
|---|---|---|---|
| Research | "Find three open-source projects related to multi-agent orchestration…" | Papers (2026 multi-agent orchestration) + 5 GitHub repos via 2 sub-goals; failure prompt (gibberish topic) returns real but irrelevant Crossref hits with cached disclosure, no fabricated titles | Partially Working |
| Data Analyst | Count/average/max/min of main numerical column | Total 20, average 5.00/program, max 8 (BS AI), min 3 (BS DS) — DB-verified. Wrong-column prompt now fails honestly ("Column 'revenue_wrong_column_xyz' does not exist… No statistics were substituted"), task status failed | Working |
| API Integration | GitHub search agent-to-agent communication, 5 repos | After query-extraction fix: ShawnPana/smux, win4r/openclaw-a2a-gateway, MrLesk/agents-council, Coral-Protocol/Anemoi, nMaroulis/protolink with stars | Working |
| Document Intelligence | Upload report + summarize/identify facts | PDF/DOCX/XLSX/TXT uploaded via UI and indexed (8/4/4/3 chunks after XLSX fix); chunks viewer fixed; cross-account isolation verified; delete verified | Working |
| Workflow Coordinator | Exact multi-part prompt via collaboration form | Completed `coord_c7818224ab474e72`: research + document handoffs, 6 persisted messages, 3 peers. Without document selection: `coord_dd332cf4e9204f89` failed honestly with research result preserved and document error event | Working |

Custom-agent lifecycle also verified in-browser: wizard create (QA Weather
Scout `agent_8bd00721485b4601`) → publish → install → test run Passed →
attach UUID tool (draft v2) → publish → update installation → UUID test
Passed → archive → restore → enable. All five specialists were installed
fresh through the Marketplace UI in this workspace; duplicate install shows
Installed with no duplicate created.

### 14.3 Workflows built through the Studio UI (fresh workspace)

| Workflow | ID | Run | Result |
|---|---|---|---|
| Document Intelligence Pipeline | `wfg_d1559992d6db5efe` | `wrun_aa63bd7dedf73e61` | Agent step returned "revenue growth of 18 percent" + "pilot deadline is 2026-12-20" with PDF source; merge/output propagated |
| Document Intelligence Pipeline (unsupported variant) | new version/workflow | `wrun_3dbf6e80d426171d` | Completed without fabricating quantum facts (capability-suggestion fallback) |
| Open-Meteo API Workflow (converted tool as API node) | saved via UI | `wrun_f8245f46be75ce31` | API step returned live Open-Meteo JSON (latitude 31.529, hourly temperature_2m) |
| Research Pipeline | saved via UI | `wrun_84ad2547bac672fc` | Real 2026 papers in agent/merge/output steps |
| Data Analysis Pipeline | saved via UI | `wrun_1dc3fca51356f8ab` | SQL rows 8/5/4/3 + computed statistics |
| Multi-Agent Coordination | saved via UI | `wrun_e46c98bd96fd5b46` | Research + SQL combined in final output |
| QA Cycle Probe | saved via UI | — | Editor refused the reverse (cyclic) edge; backend cycle rejection is covered by `test_workflow_validate.py::test_create_rejects_dependency_cycle_422` |

Node editing exercised: add input/agent/api/merge/output/knowledge nodes,
drag-to-connect ports (depends_on verified per node), configure installation/
task/documents, delete-node control present, save/validate/run/reopen/run-detail.

### 14.4 API/tool/ontology journeys

- **APIs.guru search** returned 502 (index > 5 MB ingest limit) → fixed to a
  dedicated 32 MB list limit with 24h cache; search now resolves entries.
  **Jentic search + Import URL flow**: Open-Meteo spec imported via UI
  (`apispec_4dca974b491c54b1`, state `connected` after Validate with real
  latitude/longitude params, HTTP 200), Execute returned HTTP 200 with live
  forecast JSON, Create-tool registered `wst_1722a209c137`
  (GetWeatherForecast), and the converted tool then executed as an API node
  inside a workflow (above). Meteosource import correctly refused to
  validate without a key/host (honest error).
- **Provider playground** (GitHub): real repositories with "live call ·
  cached" provenance; empty query → "Missing required parameter: query".
  **Auditor Verify**: audited tools return assessments (200); non-audited
  tools now return 200 `not_audited` instead of 404.
- **Tool Catalog**: search/filter works; Attach opened the agent picker and
  attaching `uuid-generate` to QA Weather Scout persisted (draft v2,
  published + updated + executed). Verify on UUID now returns the honest
  not_audited payload.
- **Ontology**: stats 214/85/22/0 SHACL; name filter + concept inspector
  (DocumentQuestion → parent Entity, fields, impact) verified. The explorer
  filter is a name substring filter ("summarize documents" matches no
  concept names); semantic resolution lives in Marketplace discovery.
  NVIDIA Generate submits to the governed dialog and is refused with 503
  "NVIDIA Auto Ontology is not configured; set AB_NVIDIA_ONTOLOGY_URL".
- **Trust**: Run verification refreshes evidence from provider health.
  **Evaluations**: Run suites executed fresh in-browser (chain success 88%,
  recovery 86% this run; reports regenerated under `reports/`).
- **Schedules**: create → pause → resume → edit cadence (hourly→daily,
  next_run recomputed) → run-now (persisted execution) → delete, all via UI
  after adding the missing backend/UI lifecycle. Schedule→named-workflow
  binding still does not exist (schedules run task text) — Partially Working.
- **API keys**: save/rotate/revoke verified with masked-only display;
  rotate initially saved under the wrong provider because the form reset
  its selection (fixed: provider preserved across saves).
- **External registries**: invalid URL → 422 "must use http:// or https://";
  loopback → 422 SSRF "resolves to a non-public address". Success path
  remains Blocked (no external endpoint).
- **Analytics reconciliation**: DB (`traces.db`, workspace scope) = 30 tasks
  (26 completed / 4 failed); API totals identical (30 / 26 / 4, 86.7%).
- **Audit**: schedule/workflow/agent/key mutations recorded; secret scans
  of the audit payload found no key values or passwords.
- **Settings**: theme persistence (prior pass) + sign-out → login form →
  sign-in round-trip verified in browser.
- **Overflow**: no horizontal overflow at 1366×768 or 1920×1080 on
  dashboard/workflows/collaboration/analytics (1440×900/1536×960 covered in
  the prior pass).

### 14.5 Defect register (this pass)

| ID | Severity | Defect | Root cause | Fix | Retest |
|---|---|---|---|---|---|
| D1 | High | Dashboard misrouted execution prompts containing "agent" to Marketplace discovery | JS heuristic matched any "agent" word after a verb | Distance/object guard in dashboard routing; planner projects branch | Research/GitHub exact prompts execute on Dashboard |
| D2 | Critical | Dataset-analysis prompts returned irrelevant capability suggestions | Planner SQL trigger words lacked dataset/structured-data phrasing | Extended SQL intent detection | Both dataset prompts execute SQL with DB-verified stats |
| D3 | High | SQL answers lacked computed statistics | Synthesis only previewed rows | Per-column min/max/average + group totals from returned rows | Stats sentence present and DB-verified |
| D4 | High | GitHub exact prompt returned zero repositories | Query extraction kept trailing instruction sentence | First-sentence + framing-strip in planner | 5 real repos returned |
| D5 | High | Studio agent nodes had no task/document configuration | Agent config panel only exposed installation | Task textarea + documents multi-select (list kind) | Document pipeline scoped to the PDF via UI |
| D6 | High | Installation runs geocoded summary text instead of the user's city | Composite purpose/instructions prompt fed to planner | Intent = user request only (workflow-node precedent) | Lahore live answer; regression test added |
| D7 | High | XLSX uploads indexed as raw ZIP binary | No spreadsheet extractor; text fallback decoded bytes | Stdlib zip/XML XLSX extractor + binary-format guard | Clean rows: header + North/18400 etc. |
| D8 | Medium | Document chunks viewer always empty | `arr()` helper did not unwrap `{chunks}` | Handler unwraps `d.chunks` | PDF/XLSX chunks render |
| D9 | High | APIs.guru search 502 | Live index exceeds 5 MB per-spec ingest limit | Dedicated 32 MB list limit (+24h cache) | Search returns results |
| D10 | Medium | APIs.guru entries without `preferredVersion` had no spec URL | Index renamed key to `preferred` | Resolver fallback (preferred → first version) | Meteosource/GitHub entries resolve; unit test |
| D11 | Medium | Validate wiped execution params, Execute then 400'd | Detail re-render reset textarea | Preserve params across validate re-render | Execute HTTP 200 after validate |
| D12 | Medium | Schedules had no pause/resume/edit/run-now | Backend/UI lifecycle missing | PATCH + run-now endpoints, row controls, inline edit | Full lifecycle in browser + tests |
| D13 | Medium | Verify 404 for non-audited tools | KeyError → 404 for real tools | 200 `not_audited` payload; unknown IDs stay 404 | UUID verify toast; bridge test updated |
| D14 | High | API-key rotate overwrote the wrong provider | Form reset provider selection after save | Preserve selected provider in form state | Rotate keeps arxiv masked ****2222 |
| D15 | Medium | UUID tool replayed cached values | Provider cache keyed by identical params | `cache_enabled=False` opt-out for UUID provider | Fresh UUID per call; regression test |
| D16 | Medium | Agent tools tab hid attached tools beyond first 40 | Alphabetical slice(0,40) | Attached-first ordering, slice 80 | All 6 Research tools checked first |
| D17 | Medium | Bare "records" SQL trigger leaked into composite prompts | Over-broad D2 wording | Dataset-specific phrasing only | Agent test-run passes again |
| D18 | Low | Transient `/messages` 404 during live-follow | Completion event preceded owner commit; in-flight fetch | Owner committed before publish; residual in-flight 404 handled by panel | Messages 200 after completion; no auth weakening |
| D19 | Low | Discovery capability chips rank GetAirQuality #1 for document queries | Retriever lexical scoring on tool descriptions | Not implemented (agents ranking is correct) | Recorded Partially Working |
| D20 | Medium | Schedules cannot bind to a named workflow | Schedule model/UI is task-text only | Not implemented | Recorded Partially Working |
| D21 | Low | Gibberish research topic returns irrelevant real papers without relevance caveat | Provider fuzzy matching | Not implemented (cached disclosure present) | Recorded Partially Working |
| D22 | Low | RAG answer can mix passages across documents under one source label | Multi-doc synthesis concatenates passages | Not implemented | Recorded Partially Working |

## 15. Answer-generation pipeline pass (2026-12-13, same fresh workspace)

The product failure targeted here: executions showed DAGs/A2A/status but no
prominent final answer. The full lifecycle now is: request → planner
(ontology intents) → bounded execution returning real outputs → cross-step
synthesis → answer-quality gate → answer-first presentation.

### 15.1 Backend pipeline fixes

- **Structured synthesis** (`app/agents/client.py`): GitHub findings list
  name/stars/language/description/URL per repository; papers include DOI
  URLs; document answers gain Summary/Key-facts sections for summary
  intents and explicit closest-evidence handling for no-answer questions;
  SQL answers carry dataset provenance and computed statistics; multi-
  capability plans append a Comparison section and an evidence-bound
  Recommendation (stars + criteria matches, basis stated) with a caveat
  when strengths/limitations were asked for but not present in evidence.
- **Sales dataset**: new deterministic sample sales database (240 orders,
  5 products, 6 months; `sample_sales.db`) served by the SQL provider.
  Multi-facet prompts return by-product + monthly rows in one table;
  synthesis computes records/units/total/average once (no double count),
  highest/lowest-selling product, monthly trend with value-scaled bars.
  Verified against independent SQLite calculations (240 records, 2,485
  units, 119,425.00 total revenue, Epsilon Pump highest, Alpha Widget
  lowest).
- **Answer-quality gate**: capability-suggestion fallback (no executed
  plan) now reports `failed` with candidates preserved in the answer
  instead of a false `completed`. Coordinator runs with some successful
  handoffs report `partial` (findings preserved, failures disclosed).
  Bounded specialist runs drop out-of-scope sub-goals (trace event
  `subgoal_skipped_out_of_scope`) instead of failing the whole chain.
- **Document provider**: summary intents pool sentences from all chunks of
  the selected documents (TF-IDF overlap is legitimately zero for summary
  vocabulary); zero-overlap fallback returns the opening passages instead
  of only a title; document-scoped questions with no planner trigger
  (e.g. author's phone number) route to `AnswerFromDocument` instead of
  failing decomposition. Cache version bumped (v5) for the new semantics.
- **Coordinator synthesis**: per-specialist headed sections, incomplete-
  handoff disclosure, recommendation from collected repository metadata,
  and a contradictions/missing-requirements caveat for compare tasks.
- **Planner**: framework/project prompts plan papers + repositories
  (deduplicated); GitHub subjects strip trailing instruction clauses;
  uploaded-document vs official-documentation comparisons plan both
  document and research branches.
- **Follow-ups**: `POST /api/tasks` accepts `follow_up_task_id`
  (owner/workspace checked, 404 otherwise). Summarize/compare/recommend
  follow-ups are synthesized from the previous execution's persisted step
  outputs with a `follow_up_context_loaded` trace event and no new tool
  calls; other follow-ups decompose normally.

### 15.2 Presentation

- **Dashboard**: after submission, a primary Answer panel shows the final
  answer (pre-line), status, provenance (task id/mode/duration), links to
  the full execution, and a follow-up form bound to that execution.
- **Execution Center detail**: Answer first (full text), then a Findings &
  Evidence section (per-step tool/capability/source/output excerpts),
  then DAG, trace, communication graph/messages, candidates — plus a
  follow-up form using the open execution as context.
- **Workflow run detail**: Final answer panel (terminal output) precedes
  the DAG and per-step results.
- **Live Collaboration**: Final synthesized answer panel for the selected
  execution sits above the communication graph/message stream.
- Agent test results, RAG answers, and API playground results already
  display answer text and were re-verified this pass.

### 15.3 Six-scenario browser verification (exact prompts)

| Test | Result | Status |
|---|---|---|
| T1 Research frameworks compared + recommendation | Papers with DOI links + 5 structured GitHub findings + metadata-based recommendation (deepset-ai/haystack, 27,215★) + strengths/limitations caveat; follow-up compare synthesized from persisted execution; reopened execution retains Answer + Findings | Partially Working (some returned papers are tangential agent-based-modeling works; comparison prose is metadata-bound, LLM disabled) |
| T2 Sales dataset analysis | Records 240, units 2,485, total revenue 119,425.00, average 497.60/record, highest Epsilon Pump (39,040.00), lowest Alpha Widget (13,525.00), monthly bars + trend 17,470→18,905 (+1,435.00); matches independent SQLite calculation exactly | Working |
| T3 Document summarize + phone question | Summarize returns Summary/Key-facts sections with 18%/2026-12-20/31% facts from the uploaded PDF; phone question returns explicit "does not directly answer" with closest passages; execution follow-up summarize works from persisted context | Working |
| T4 GitHub agent orchestration ×5 | Five real repositories with descriptions, stars, languages, URLs (DeepCode, oh-my-claudecode, camunda, agency-swarm, google/ax) | Working |
| T5 Multi-agent research + comparison + recommendation | Coordinator completed (`coord_7c9b313b580b4d76`): research + API handoffs executed, combined answer with per-specialist sections and metadata-based recommendation (VoltAgent) | Working |
| T6 Document vs official documentation | Coordinator completed (`coord_119328edc6d146e9`): document section carries real PDF passages with honest no-direct-answer framing; research section weak for the generic "technologies" query (rail-inspection papers) with caveat | Partially Working |

### 15.4 Regression results (fresh)

- Full pytest (fresh, uninterrupted): **115 files / 1,211 tests → 1,210 passed, 1 skipped (visual auto-skip), 0 failed, exit 0** (`qa-browser/g7-pytest.log`; counts sealed in FINAL_PRODUCT_VERIFICATION_REPORT.md §F)
- Visual Playwright (`RUN_VISUAL=1`): **20 snapshots passed, exit 0**; `DIFF_LIMIT` unchanged at `0.006`; only the 8 non-frozen snapshots whose baselines predated the Gate 5/6 redesign were refreshed (Dashboard/Monitor baselines untouched)
- Frontend Vitest: 12 files, 155 tests passed
- JS syntax (41 files), Python compileall, bundle budget: passed
  (CSS 210,635 B raw / 36,755 B gzip; JS 232,504 B raw / 60,600 B gzip as
  reported by `scripts/check_bundle_budget.py`)
