# AgentBazaar — Final Product Verification Report

**Date:** 2026-12-13 · **Branch:** `main` · **Baseline commit:** `e0d7840` (pushed) +
uncommitted QA/UI/NLP passes documented herein. **No commit/push was made for the
uncommitted changes** (awaiting explicit permission).

Companion documents: `AGENTBAZAAR_PRODUCT_DEFINITION.md`,
`AGENTBAZAAR_SYSTEM_INTEGRATION_MAP.md`, `PRODUCT_IMPLEMENTATION_TODO.md`,
`PRODUCT_ACCEPTANCE_TESTS.md`, `FINAL_PRODUCT_COMPLETION_TODO.md`,
`UI_REDESIGN_TODO.md`, `COMPREHENSIVE_PRODUCT_GAP_REPORT.md` (§14–§16),
`NLP_DAG_ROOT_CAUSE_AND_FIX.md`, `GROQ_AGENT_CREATION_IMPLEMENTATION_PLAN.md`.

Statuses use only: Working / Partially Working / Broken / Blocked / Not Implemented.

## A. Page-by-page results

### A.1 Inventory: original → final (navigation consolidation)

| | Count | Detail |
|---|---|---|
| Original nav entries (git HEAD) | **23** | dashboard, my-agents, marketplace, skills, workflows, providers, provider-catalog, tool-catalog, registries, documents, rag, ontology, executions, collaboration, schedules, monitoring, analytics, trust, evaluations, audit, settings, admin, api-keys |
| Final nav entries | **19** | dashboard, my-agents, marketplace, workflows, providers, registries, documents, rag, executions, collaboration, schedules, monitoring, analytics, trust, evaluations, audit, settings, admin, api-keys |

Merged / removed (nav only — every page and backend capability remains reachable; no backend removal):

| Entry | Decision | Where it went |
|---|---|---|
| `skills` | **MERGED** | Marketplace → `Agents \| Skills` tabs; `/skills` still renders standalone (one h1) |
| `provider-catalog` | **MERGED** | API Marketplace → `Discover \| Provider inventory \| Tools` tabs; `/provider-catalog` standalone kept |
| `tool-catalog` | **MERGED** | API Marketplace → Tools tab; `/tool-catalog` standalone kept |
| `ontology` | **REMOVED from nav** | Ontology stays internal (governance pages only, no normal nav entry per requirements) |

Other G6 hierarchy decisions: Settings + API Keys + Administration + Approvals/Help/Docs now share **one
configuration shell** (`configRail`); Monitoring owns runtime health, Analytics owns usage only
(no duplicate metric cards — `gate6-shell-evidence.json` 40/40).

| Page | Expected behavior | Implemented | Browser tested | Result | Evidence |
|---|---|---|---|---|---|
| Dashboard | NL composer → plan → execute → answer panel + follow-up; recent activity/health | Yes | Yes (sales, research, compare, transform, renewable, summarize prompts) | Working | MANUAL m01–m05; stage11/14 |
| Agent Marketplace | Search/filter/NL discovery, detail, install with dependency check | Yes | Yes (fresh installs ×5, duplicate guard) | Working | Stage1 |
| Skills | Real catalogue or honest empty state | Yes (empty) | Yes | Working | Page sweep |
| My Agents | Lifecycle: create/configure/test/disable/archive/restore | Yes | Yes (wizard→publish→install→test→archive→restore; tools tab fix) | Working | Stage6a–6f |
| API Marketplace | Search/import/validate/execute/convert operations | Yes | Yes (Jentic+APIs.guru, validate 200, execute 200, convert) | Working | Stage5b–5f |
| Provider Catalog | Inventory, health (tested-aware), configure/verify/test | Yes | Yes (playground live + invalid) | Working | Stage6a |
| Tool Catalog | Search/schemas/verify/attach/execute in runtime | Yes | Yes (attach→draft→publish→run) | Working | Stage9-A |
| External Registries | Register validated external agents | Partially (validation real; no endpoint) | Invalid/SSRF refusals verified | Blocked | Stage8d |
| Documents & Knowledge | Upload/index/chunks/search/delete/isolation | Yes | PDF/DOCX/XLSX/TXT uploaded, indexed, deleted, isolation | Working | Stage3 |
| RAG Workspace | Retrieval inspector + grounded answer + honest no-evidence | Yes | Supported + unanswerable questions | Working | Stage4, MANUAL m08 |
| Workflow Studio | Build/configure/connect/validate/save/reopen/execute/inspect | Yes | 9 UI-built workflows executed incl. all node types | Working | Stage7/9/10/12/14 |
| Schedules | Create for task/workflow, pause/resume/edit/trigger/delete | Yes | Full lifecycle + workflow-bound run | Working | Stage8b/13 |
| Execution Center | Search/filter, answer-first detail, findings/trace/A2A | Yes | Search + open + reopen after reload | Working | MANUAL m15 |
| Live Agent Collaboration | Real graph/stream/replay/final answer | Yes | Coordinator runs via form, replay clicked | Working | MANUAL m13/m14 |
| Ontology Explorer | Stats/graph/search/inspector/governance | Yes (NVIDIA generation blocked) | Filter + inspector; generate refused 503 | Partially Working | Stage8b/d |
| Trust Center | Evidence-backed trust + verification refresh | Yes | Run verification toast | Working | Stage8b |
| Evaluations | Suites run + reports | Yes | Run suites fresh in browser | Working | Stage8c |
| Audit Logs | Mutations recorded, secrets redacted | Yes | Audit inspected + secret scan clean | Working | §14.4 |
| Monitoring | Real metrics/health/breakers | Yes | Page + metrics endpoint | Working | Stage sweeps |
| Analytics | Real aggregates reconciled to DB | Yes | API vs traces.db exact match (30=30) | Working | §14.4 |
| Settings & Admin | Settings persist; role gates server-side | Partially (no member-management UI) | Theme save/restore, sign-out/in | Partially Working | Stage8d |
| API Keys | Save/rotate/revoke masked, encrypted | Yes | Rotate keeps provider (fixed), no leaks | Working | Stage8d |

## B. User journey results

| Journey | Expected result | Actual result | Pass/fail | Evidence |
|---|---|---|---|---|
| Request → answer (Dashboard) | NL understood, executed, answer shown | Sales/research/compare/transform/renewable/summarize prompts answered in panel | Pass | Stage11/14, MANUAL |
| Marketplace → install → configure → test → execute | Real installed resource executes bounded tools | 5 specialists + custom scout lifecycle | Pass | Stage1/6 |
| API import → validate → execute → create tool → workflow node | Reusable operation executes live | Open-Meteo journey complete incl. workflow API node | Pass | Stage5/9 |
| Document upload → RAG → grounded answer | Chunks + citations; honest no-evidence | PDF/DOCX/XLSX indexed; phone question refused honestly | Pass | Stage3/4, MANUAL m07/m08 |
| DAG create → save → reopen → execute → final answer | Node I/O genuine, final output persisted | 9 UI workflows completed; blocked records on failure | Pass | Stage7/10/12/14 |
| Multi-agent coordinator | Delegation + collection + synthesis | Completed + partial scenarios with persisted messages | Pass | Stage4/11 |
| Schedule → trigger → execution history | Real persisted execution | Task + workflow-bound schedules executed | Pass | Stage8b/13 |
| Evaluation run | Fresh reports | Suites rerun in browser, reports regenerated | Pass | Stage8c |
| Final answer generation (Phase 1) | Real LLM/tool-backed answer, grounded, persisted, shown in Studio | Installed-agent run `completed` with source-disclosed market answer grounded in the executed tool step; durable DAG final answer rendered in Studio and survives reload | Pass | Journey J 18/18, `journey-j/` |
| Ontology proposal → review → promotion | Governed pipeline | Generation refused 503 (not configured); pipeline code-tested | Blocked | Stage8c |

## C. Agent acceptance matrix

| Agent | Installation | Configuration | Real execution | Correct answer | Workflow reuse | Result |
|---|---|---|---|---|---|---|
| Research Agent | Installed (fresh) | Tools verified (6/6) | Papers + repos via bounded run | Yes (structured, caveated) | Research Pipeline + Chain + Branching nodes | Working |
| Data Analyst Agent | Installed | SQL + transform tools | University + sales SQL | Yes (DB-verified figures) | Data Pipeline, Chain downstream, Failure pipeline | Working |
| API Integration Agent | Installed | GitHub/etc tools | GitHub search exact prompt | Yes (5 repos w/ URLs) | Coordinator handoffs | Working |
| Document Intelligence Agent | Installed | Default documents settable | Summarize/phone via test form | Yes (grounded / honest no-answer) | Doc Pipeline + knowledge branches | Working |
| Workflow Coordinator Agent | Installed | 10 tools | Coordinator endpoint via collab form | Yes (combined sections, partial honesty) | Multi-Agent workflow node | Working |
| QA Weather Scout (custom) | Created→published→installed | Wizard + attached UUID tool | Lahore weather + UUID test runs | Yes | Studio node select lists it | Working |

## D. Workflow acceptance matrix

| Workflow | Saved | Reopened | Executed | Node outputs verified | Final answer verified |
|---|---|---|---|---|---|
| Document Intelligence Pipeline | Yes (UI) | Yes | `wrun_aa63bd7dedf73e61`, rerun in tour | Yes (18%, 2026-12-20, source PDF) | Yes |
| Research Pipeline (UI) | Yes | Yes | `wrun_84ad2547bac672fc` | Yes (papers) | Yes |
| Data Analysis Pipeline (UI) | Yes | Yes | `wrun_1dc3fca51356f8ab` | Yes (SQL rows+stats) | Yes |
| Multi-Agent Coordination (UI) | Yes | Yes | `wrun_e46c98bd96fd5b46` | Yes | Yes |
| Open-Meteo API Workflow | Yes | Yes | `wrun_f8245f46be75ce31` | Yes (live JSON) | Yes |
| QA Agent Chain Pipeline | Yes | Yes | `wrun_75dec4148342b384` | Yes ($n2.answer reached analyst) | Yes |
| QA Branching Pipeline | Yes (after fit) | Yes | `wrun_93e47b8a528a0e5f` | Yes (merge once, both branches) | Yes |
| QA Node Types Pipeline | Yes | Yes | `wrun_88e2f36415e26df4` | Yes (tool→condition→auditor) | Yes |
| QA Parallel Pipeline | Yes | Yes | `wrun_0d3bda96b80f382c` | Yes (both tool outputs) | Yes |
| QA Failure Pipeline | Yes | Yes | `wrun_b169eaee25c479c6` | Yes (failed node named; output `blocked`) | Yes (honest failure) |

## E. Answer quality

- **Correctness:** Sales figures match independent SQLite calculation exactly; document facts trace to chunks; GitHub/paper links are real returned URLs.
- **Completeness:** Structured sections (findings/comparison/recommendation/caveats) for research/API tasks; per-step previews elsewhere. Deep prose comparison remains metadata-bound without an LLM (Blocker B4/G1).
- **Groundedness:** Document answers quote retrieved passages; no-answer cases say so explicitly; discovery fallback never executes. Since Gate 6, evaluation suites also score answer groundedness deterministically (sentence token-recall against executed step outputs + numeric evidence check; `None`/“not scored” when no evidence exists — `app/evaluation/groundedness.py`, `tests/test_groundedness.py` 9/9).
- **Citations:** Papers carry DOI URLs, repos carry GitHub URLs, documents carry names + chunk indices, SQL carries executed SQL + provenance.
- **Calculations:** Computed in synthesis from returned rows (totals/averages/min/max/trend) — verified against DB.
- **Follow-up continuity:** Dashboard + execution follow-ups synthesize from persisted executions (owner-checked); verified for summarize/compare.
- **Failure handling:** `failed` (no plan / no completed steps), `partial` (some findings preserved), blocked downstream records, wrong-column refusal without substitution.

## F. Automated tests (fresh final run)

- Full pytest (**115 files / 1,211 tests**, visual excluded from the fresh run): **1,210 passed,
  1 skipped (`test_visual.py` auto-skip without `RUN_VISUAL=1`), 0 failed** — `PYTEST_EXIT=0`
  (`AB_LLM_PROVIDER=none`, log `qa-browser/g7-pytest.log`). Re-verified after the Gate 7
  breadcrumb fix: the 7 suites that read `app.js` + `test_groundedness.py` → **44 passed**.
- Visual Playwright (`RUN_VISUAL=1`, `DIFF_LIMIT 0.006` unchanged): **20 snapshots passed (exit 0)**.
  4 non-frozen pages had drifted from baselines written *before* the Gate 5/6 redesign
  (Marketplace 19.9% = `Agents | Skills` tabs, Library 19.4%, Help 5.1%, Settings 2.0% = config
  shell rail): DOM-probed as correct (right `h1`, tabs/rail present, no overflow, 0 page errors),
  then **only those 8 snapshot files refreshed** — `dashboard-*` and `monitor-*` baselines left
  byte-untouched (original 12/13 timestamps). Frozen Dashboard still passes at **0.448%**.
- Frontend Vitest: **12 files, 155 tests passed**
- JS syntax (41 files), Python compileall, bundle budget: **passed**
  (script-reported CSS 210,635 B / 36,755 B gzip; JS 232,504 B / 60,600 B gzip —
  the budget script measures top-level static bundles only)
- Browser sweeps: 23 pages + 5 detail routes, 0 page/console errors in final sweeps,
  no horizontal overflow at 1366×768 / 1440×900 / 1536×864 / 1536×960 / 1920×1080 spot checks.

## G. Browser evidence

- Headed manual tour: `qa-browser/manual/m01–m19` (dashboard answers, agent test,
  doc chunks, RAG, studio run, collab replay, execution detail, spec execute, ontology).
- Headless stage evidence: `qa-browser/stage*.json` + PNGs (installs, documents,
  RAG/coordinator, API journey, schedules, workflows, scenarios, NLP/DAG).
- UI before/after: `qa-browser/ui-before/` vs `ui-after/` (23 pages @1440;
  dashboard also @1366×768, 1536×864, 1920×1080).
- Execution-trace fix evidence: `qa-browser/pres-check/exec-trace-fixed2.png`
  (readable labels, proportional forest bars, durations) + clicked inspector.
- **Redesign-gate evidence pack (Gates 3–7), all in `qa-browser/`:**
  - Journey A (agent create→publish→install→run): `journey-a-ui-evidence.json` 8/8 + `gate3/` (26 PNGs).
  - Journey C/D (live execution, coordinator, SSE): `journey-cd-strict-evidence.json` 7/7.
  - Journey E (document intelligence): `journey-e-evidence.json` 3/3; long-workflow `long_workflow` 17/17.
  - Journey B keyless (discover→credentials→validate→execute→attach): `journey-b/` **14/14**, 5 PNGs —
    console IP cross-checked against an independent `POST /api/tools/ipify-ip/invoke` (identical value).
  - Journey F (controlled failure, retries 3/3, persisted details): `journey-f/` **19/19**, 2 PNGs.
  - Failure isolation (sync+durable+recover): `failure-path/` evidence JSON.
  - Gate 5 tabs consolidation: `gate5-tabs/` **36/36**, 11 PNGs; provider detail `gate5-provider-detail/` 14/14.
  - Gate 6 shell + groundedness: `gate6-shell/` **40/40**, 4 PNGs.
  - Gate 7 resolutions (1366/1440/1536/1920 × 26 pages, hover/focus/reduced-motion):
    `gate7-resolutions/` **18/18**, 4 PNGs.
  - Groq live-call evidence: `gate7-groq-evidence.json` (success, `GROQ_OK`, no key material).
  - Journey J (final answers, Phase 1 priority): `journey-j/` **18/18**, 2 PNGs —
    direct installed-agent run `completed` with a real market answer, value grounded in the
    executed `coingecko-price` step output, source disclosed, answer persisted on the task
    record; durable DAG agent run `completed` with a non-empty final answer equal to the step
    answer; Studio **Final answer** section renders it and survives a full reload.
  - DAG evidence: Journey C strict run detail renders the **execution DAG SVG** with this run's
    own 5 steps (`journey-cd-strict-evidence.json`), Journey B workflow node carries live tool
    output, Journey J durable agent run exposes `outputs` + final answer (`journey-j/` 18/18);
    10 saved workflows with verified node outputs in §D.
  - **Evidence pack totals (`qa-browser/`):** **349 PNGs + 65 JSONs** — root level
    150 PNGs + 49 JSONs, per-gate/per-journey directories 199 PNGs + 16 JSONs
    (gate3 26 · gate4 20 · gate5-tabs 11 · gate5-provider-detail 4 · gate6-shell 4 ·
    gate7-resolutions 4 · journey-b 5 · journey-f 2 · journey-j 2 · long-workflow 5 ·
    failure-path 1), plus `ui-before/` 23 vs `ui-after/` 26 redesign pairs and the
    17-shot manual tour.

## H. Remaining issues

| # | Issue | Severity | Impact | Next action |
|---|---|---|---|---|
| R1 | Discovery capability chips can rank irrelevant tools first (D19) | Medium | Misleading evidence chips; agent ranking itself correct | Retriever ranking rework (stemming landed; needs TF/IDF tuning + evaluation) |
| R2 | RAG multi-doc answers mix passages under one source label (D22) | Low | Attribution imprecision | Per-claim source grouping in synthesis |
| R3 | Gibberish research topics return irrelevant real papers (D21) | Low | Noise presented as works (cached disclosure present) | Relevance coverage caveat/threshold in research synthesis |
| R4 | ~~Evaluations don't score groundedness/correctness~~ **FIXED (Gate 6)** | Medium | Was: suites measured completion/recovery/substitution only | Deterministic claim-evidence scorer wired into chains/ablations/baselines + Evaluations UI card/column/method disclosure; `tests/test_groundedness.py` 9/9; suites re-run (`chain_groundedness 0.54`, `ablation_groundedness 0.5701`) |
| R5 | No member invite/user-management UI | Medium | Admin persona incomplete | Backend member routes + Settings UI |
| R6 | Schedule→workflow existed only after this pass; workflow templates gallery absent | Low | Manual workflow building required | Template presets from saved workflows |
| R7 | Live mid-run collaboration screenshot not captured | Low | Live mode verified via dashboard SSE + replay, not a mid-run collab capture | Capture during a long coordinator run |
| B1–B5 | External blockers: real credentials, external A2A endpoint, NVIDIA config, gateway worker. **LLM/Groq unblocked:** `GROQ_API_KEY` bridged server-side (`app/config.py`), `/api/health` reports `llm_enabled=true provider=groq`, live completion verified (`GROQ_OK`, model `qwen/qwen3.8-27b`, ~2 s — `gate7-groq-evidence.json`, no key material recorded) | — | Credentialed/live-governance paths remain unverified | Exact unblock steps in PRODUCT_IMPLEMENTATION_TODO |

## I. Git state

- Branch: `main` · HEAD at last push: `e0d7840` (verified identical to `origin/main` via GitHub API at push time).
- Since then: uncommitted changes from the QA, answer-pipeline, NLP/DAG, schedule-binding,
  health-honesty, UI-redesign, and documentation passes (code, tests, docs, refreshed
  visual baselines + evaluation reports).
- **Diffstat at Gate 7 (final-verification time):** 92 changed paths — **74 modified**
  (`74 files changed, 4959 insertions(+), 1682 deletions(-)`) + **18 new/untracked**
  (13 docs, `run_fresh_pytest.py`, `app/evaluation/groundedness.py`, 3 new test files).
  Immutable gates (`scripts/check_bundle_budget.py`, `tests/test_visual.py`) show **no diff**.
- **No commit or push was made for these changes** — awaiting explicit permission.
- Immutable gates unmodified: `scripts/check_bundle_budget.py`, `DIFF_LIMIT = 0.006` in `tests/test_visual.py`.
