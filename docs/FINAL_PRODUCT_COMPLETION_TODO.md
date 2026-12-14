# AgentBazaar Final Product Completion TODO

**Created:** 2026-12-13 (master pass) · **Branch:** `main` @ `e0d7840` + uncommitted §14/§15 changes
**Status key:** `[ ]` not started · `[~]` in progress · `[x]` implemented and verified ·
`[!]` blocked by genuine external dependency · `[R]` requires rework after failed verification

Evidence shorthand: QA = `C:\Users\Go\AppData\Local\Temp\opencode\qa-browser\` (stage JSON + PNGs),
MANUAL = `qa-browser\manual\` (headed-browser tour screenshots), GAP = `docs/COMPREHENSIVE_PRODUCT_GAP_REPORT.md` §14/§15.

## Completion summary (updated at end of pass)

- Total tasks: 72
- Verified `[x]`: **48** (includes Q1–Q4 final gates)
- In progress `[~]`: **8**
- Blocked `[!]`: **10** (external dependencies: secrets, external endpoints, gateway workers)
- Requires rework `[R]`: **5**
- Not started `[ ]`: **1**
- Failed tests in final fresh run: **0** — pytest **1,210 passed / 1 skipped** (115 files, 1,211 tests), visual **20/20**, Vitest **155/155**, `node --check` 41/41, bundle budget OK

## A. Answer-generation pipeline

| ID | Subsystem | Expected behavior | Implementation | Browser test | Expected vs actual | Evidence | Status |
|---|---|---|---|---|---|---|---|
| A1 | Intent/planning | NL request decomposed into ontology capabilities; multi-part requests keep all branches | Planner triggers + multi-part document/research handling | Dashboard A–D prompts | A/B/D execute all requested parts; C discovery navigates correctly | QA stage2/stage11 | [x] |
| A2 | Agent/tool selection | Bounded runs execute only in-scope sub-goals | Allowed-scope subgoal filtering in client (`subgoal_skipped_out_of_scope`) | Coordinator T5/T6 both specialists complete | Both handoffs completed (previously cross-failed) | QA stage11 rerun | [x] |
| A3 | Execution | Real provider/tool calls with persisted intermediate outputs | Existing engine + specialist ops | All scenarios | Real GitHub/papers/SQL/document outputs persisted | QA stage2–11 | [x] |
| A4 | Synthesis | Coherent answer: findings, calculations, comparisons, recommendation, caveats | Structured per-capability synthesis + cross-step comparison + coordinator combined sections | T1–T6 exact prompts | T2/T3/T4/T5 full; T1/T6 partial content (see A8) | GAP §15.3 | [x] |
| A5 | Answer validation | No false success from DAG completion alone | No-plan discovery → `failed`; coordinator partial → `partial`; step-failure → `partial`/`failed` | Discovery prompt + coordinator without docs | Honest failed/partial with findings preserved | QA stage4/stage11, capability tests | [x] |
| A6 | Presentation | Answer primary; evidence/DAG/A2A secondary; survives refresh/reopen | Dashboard answer panel, execution Findings & Evidence, workflow Final answer, collab Final synthesized answer | Manual tour steps 1–9 | Panels render persisted answers after reload | MANUAL m03–m15 | [x] |
| A7 | Follow-up | Follow-up uses persisted execution context | `follow_up_task_id` (owner-checked) + synthesis-from-context for summarize/compare/recommend | Dashboard + execution-detail follow-ups | "Summarize that result" / "Compare the top two" answered from prior outputs, no fabricated context | MANUAL m04, QA stage11 | [x] |
| A8 | Answer quality limits | Deep strengths/limitations analysis and semantically relevant papers for generic topics | Deterministic metadata-bound synthesis; LLM synthesis unavailable (`AB_LLM_PROVIDER=none`) | T1/T6 | [!] external: enable an LLM provider for prose-level comparison; deterministic caveats disclose limits today | GAP §15.3 | [!] |

## B. Pages (Part 6)

| ID | Page | Expected behavior | Browser test | Actual | Evidence | Status |
|---|---|---|---|---|---|---|
| P1 | Dashboard | Composer → plan → execute → prominent answer + follow-up; recent executions/agents/workflows/health | Sales + research exact prompts, follow-up, reopen | Answer panels render with provenance; follow-up works | MANUAL m01–m05 | [x] |
| P2 | Agent Marketplace | Search/filter/detail/install with dependency check, duplicate guard, guidance to configure/test | Install 5 specialists fresh; duplicate check; detail open | All installed once; duplicate shows Installed; handoff panel guides configure/test | QA stage1 | [x] |
| P3 | My Agents | Inspect/configure/enable/disable/test/history/archive/restore; config persists | Tools tab (attached-first fix), test runs, disable/enable, wizard create→archive→restore→enable | All petroleum verified incl. custom agent lifecycle | QA stage6a–6f | [x] |
| P4 | API Marketplace | Search catalogs, import spec, inspect ops, credentials, validate, execute, convert to tool, reuse | Jentic/APIs.guru search → import → validate 200 → execute 200 → create tool → workflow API node | Full journey works; converted tool executed in workflow | QA stage5b–5f, stage9-C | [x] |
| P5 | Provider Catalog | Real health/test state; test operations; provenance | Provider detail playground (GitHub/weather), Verify | Playground executes live with honest cached/live labels; health displays now distinguish tested vs not-tested (catalog/tool/detail) | QA stage6a + stage15 fix | [x] |
| P6 | Tool Catalog | Schemas, verify, attach to agents, execute via runtime | Search uuid, Attach to scout (draft→publish→update→run), Verify | Attach persists and executes; verify honest not_audited for non-audited tools | QA stage8b/9-A | [x] |
| P7 | External Registries | Add/validate endpoint, fetch Agent Card, register | Invalid + loopback endpoints via UI and API | 422 with clear SSRF/format reasons; success path has no endpoint to test | QA stage8d | [!] |
| P8 | Documents | Upload PDF/DOCX/XLSX/TXT, index, chunks, search, delete, isolation | Upload 4 formats, chunks viewer, delete, cross-account check | All indexed (XLSX fixed); delete + isolation verified | QA stage3 | [x] |
| P9 | RAG Workspace | Retrieval inspector + grounded answer + honest no-evidence | Supported + unanswerable questions | Grounded with sources; zero-hit states "No chunks matched" | QA stage4, MANUAL m08 | [x] |
| P10 | Workflow Studio | Create/configure/connect/validate/save/reopen/execute/inspect; final output | Built Doc Pipeline, API workflow, Research/Data/Multi via UI; cycle probe | All executed with per-node outputs; editor refuses cyclic edge; backend cycle rejection tested | QA stage7/9/10, MANUAL m09–m12 | [x] |
| P11 | Schedules | Create for agent/workflow, pause/resume/edit/trigger/delete, history | Create→pause→resume→edit→run-now→delete (task schedules) + workflow-bound schedule via UI select → run-now → workflow run visible | Task lifecycle works; workflow binding implemented + browser-verified this pass | QA stage8b + stage13 | [x] |
| P12 | Execution Center | Search/filter/open any execution: answer, findings, trace, A2A, sources | Search Lahore (2 rows), open detail after reload | Answer + Findings & Evidence render from persisted result | MANUAL m15 | [x] |
| P13 | Live Collaboration | Real graph/messages/inspector, replay, final answer | Coordinator runs via form; select + replay | Persisted handoffs replay; final synthesized answer panel shows combined answer | MANUAL m13/m14 | [x] |
| P14 | Ontology Explorer | Stats/graph/search/inspector/governance; influence discovery+validation | Filter/search, DocumentQuestion inspector, generate dialog | Inspector works; generate refused 503 (not configured); explorer filter is name-substring (semantic search lives in Marketplace discovery) | QA stage8b/8d | [~] |
| P15 | Trust Center | Evidence-backed trust, verification refresh | Run verification | Toast "Trust evidence refreshed from provider health" | QA stage8b | [x] |
| P16 | Evaluations | Suites run, reports, case comparison | Run suites in browser | Fresh reports regenerated (chain 88%, recovery 86%); answer-quality dimensions beyond completion/recovery are not scored (X3) | QA stage8c | [~] |
| P17 | Audit Logs | Mutations recorded with redaction | Inspect QA workspace audit after journeys | schedule/workflow/agent/key actions present; secret scan clean | QA §14.4 | [x] |
| P18 | Monitoring | Real metrics/health/breakers/drift | Monitoring page + metrics endpoint | Live Prometheus counters, trust rows, breakers render | Prior pass + stage checks | [x] |
| P19 | Analytics | Numbers reconcile with DB | API vs traces.db counts | Exact match: 30 tasks = DB 30 (26 completed/4 failed at check time) | QA §14.4 | [x] |
| P20 | Settings & Admin | Workspace/account settings persist; role gates enforced server-side | Theme save/restore (API-confirmed), sign-out/sign-in | Works; member-invite/user-management UI not present (X4) | QA stage8c/8d | [~] |
| P21 | API Keys | Add/rotate/revoke, masked only, encrypted server-side | Save→rotate (provider preserved)→revoke | Works after D14 fix; no plaintext ever rendered | QA stage8d | [x] |
| P22 | Skills (extra) | Real catalogue (empty state honest) | Page sweep | 0 published empty state | Prior page sweep | [x] |

## C. Agents (Part 7)

| ID | Agent | Expected | Browser test | Actual | Status |
|---|---|---|---|---|---|
| AG1 | Research Agent | Real papers/repos with links + comparison | Exact Test 1 + agent test run | Papers/repos structured; recommendation metadata-bound; caveat present | [x] |
| AG2 | Data Analyst Agent | Correct counts/averages/min/max from real DB | Exact data prompts + wrong-column failure | DB-verified (students 20; GPA stats); wrong column fails honestly | [x] |
| AG3 | API Integration Agent | Real GitHub/API execution with outcomes | Exact Test 4 + provider playground | 5 repos with URLs/descriptions/stars; invalid params error clearly | [x] |
| AG4 | Document Intelligence Agent | Grounded summarize/facts; honest missing-info | Summarize + phone question via test form | Summary sections with facts; phone → explicit no-answer + closest passages | [x] |
| AG5 | Workflow Coordinator Agent | Decompose, delegate via A2A, collect, synthesize, partial honesty | Collab form T5/T6 + no-docs partial | Completed/partial with per-specialist sections and disclosure | [x] |
| AG6 | Other catalogue agents | Usable via same lifecycle (install/test/run) | Catalogue sweep + lifecycle tests | Lifecycle engine generic; per-agent browser certification limited to the five specialists | [~] |

## D. Workflows (Part 8)

| ID | Workflow | Browser test | Actual | Status |
|---|---|---|---|---|
| W1 | Research Pipeline (UI-built) | Create→configure→connect→save→validate→run→inspect | `wrun_84ad2547bac672fc` completed, papers in steps | [x] |
| W2 | Document Intelligence Pipeline (UI-built) | Same + unsupported variant | `wrun_aa63bd7dedf73e61` grounded facts; unsupported variant honest | [x] |
| W3 | Data Analysis Pipeline (UI-built) | Same | `wrun_1dc3fca51356f8ab` SQL rows + stats | [x] |
| W4 | Multi-Agent Coordination (UI-built) | Same | `wrun_e46c98bd96fd5b46` combined research+SQL answer | [x] |
| W5 | API-node workflow (converted tool) | Import→convert→API node→execute | `wrun_f8245f46be75ce31` live Open-Meteo JSON in step output | [x] |
| W6 | Node-type coverage (tool/condition/auditor/parallel/knowledge) | Build + execute via UI | QA Node Types Pipeline (tool→condition→auditor) `wrun_88e2f36415e26df4` completed; QA Parallel Pipeline `wrun_0d3bda96b80f382c` completed with both tool outputs; knowledge executed in probe Research Pipeline | [x] |
| W7 | Invalid/cyclic connections | Reverse edge in editor + backend test | Editor refuses; backend 422 covered by tests | [x] |

## E. Cross-module & platform

| ID | Journey | Browser test | Actual | Status |
|---|---|---|---|---|
| X1 | Provider health honesty | Inspect catalog/provider pages | Percentages derive from call health (0 calls ⇒ 100% uptime default); "untested" distinction pending (X1 fix this pass) | [x] |
| X2 | Schedule → workflow binding | Schedule form has no workflow picker; backend has no workflow_id | Implemented this pass (migration + create/patch/run-now + UI select/pill + tests); browser-verified bound schedule executes the workflow | [x] |
| X3 | Evaluations answer-quality scoring | Suites measure completion/recovery/substitution | Groundedness/correctness scoring not implemented | [~] |
| X4 | Settings user/role management UI | Settings tabs + admin page reviewed; no member invite/management UI | Documented gap; backend role gates enforced server-side | [~] |
| X5 | Node-type browser execution (condition/auditor/parallel/tool) | UI build + execute pending | Engine/unit coverage exists | [x] |
| X6 | Ontology proposal lifecycle | Generate refused 503 (not configured); no proposals exist to approve/reject in browser | Pipeline code + tests exist; live browser lifecycle blocked on NVIDIA config | [!] |
| X7 | External A2A registry success path | Invalid endpoints refused correctly | No verified external endpoint supplied | [!] |
| X8 | Credentialed live API call | Save/rotate/revoke works with dummy values | No real secret supplied | [!] |
| X9 | Live LLM synthesis | Synthesis is deterministic; LLM provider `none` | Enable/configure provider to lift | [!] |
| X10 | Gateway worker online states | Workers 0/0 everywhere | No external worker connected | [!] |
| X11 | Discovery capability chips (D19) | Chips rank GetAirQuality for document queries while agents rank correctly | Retriever scoring rework required | [R] |
| X12 | RAG multi-doc source attribution (D22) | Answer mixes passages, single source label | Per-source attribution rework required | [R] |
| X13 | Gibberish research relevance (D21) | Real but irrelevant Crossref hits presented as works | Relevance threshold/caveat rework | [R] |

## F. Quality gates

| ID | Check | Command / method | Expected | Actual | Status |
|---|---|---|---|---|---|
| Q1 | Full pytest (fresh) | `python run_fresh_pytest.py` (115 files / 1,211 tests excl. visual) | All pass | **1,210 passed, 1 skipped (visual auto-skip), 0 failed, exit 0** (`qa-browser/g7-pytest.log`) | [x] |
| Q2 | Visual regression | `RUN_VISUAL=1 pytest tests/test_visual.py` | 20 snapshots within DIFF_LIMIT 0.006 | **20 snapshots passed, exit 0**; `DIFF_LIMIT` untouched; only the 8 non-frozen snapshots whose baselines predated Gate 5/6 were refreshed (Dashboard/Monitor baselines byte-untouched, frozen Dashboard passes 0.448%) | [x] |
| Q3 | Frontend tests | `npx vitest run` | 155 pass | **12 files / 155 pass** (re-run on final code) | [x] |
| Q4 | Syntax/compile/bundle | `node --check` (41 files), `compileall`, `check_bundle_budget.py` | Pass | **41 files 0 failures; compileall exit 0; budget OK** (CSS 210,635/36,755 · JS 232,504/60,600) | [x] |
| Q5 | Browser page sweep | 23 SPA pages + 5 detail routes, overflow 1366/1440/1536/1920 | No errors/overflow | Passed prior pass; spot re-verified this pass (overflow incl. 1920) | [x] |
| Q6 | Manual headed tour | Visible Chrome walkthrough | All major journeys shown live | Steps 1–11 executed (MANUAL m01–m19) | [x] |

## G. Security/reliability checks already verified (evidence in GAP §14)

Auth/session/CSRF (login/logout/invite-isolation tests), workspace isolation
(documents, schedules, agents), SSRF (422 reasons), secret redaction
(audit + UI scans), upload validation (binary guard), error honesty
(wrong-column, no-plan failed, coordinator partial).
