# AgentBazaar — Product Acceptance Tests (actual results)

Executed 2026-12-13 against the live app (fresh QA workspace
`ws_6644d0916e05e19e`, headed + headless Chrome). Evidence root:
`C:\Users\Go\AppData\Local\Temp\opencode\qa-browser\` (stage JSON + PNGs,
`manual\` tour screenshots). Statuses use only:
Working / Partially Working / Broken / Blocked.

## Test 1 — Marketplace: find, inspect, install, configure, run Research Agent

- **Journey:** Marketplace search → card (installed state after install) →
  Install (dependency-checked panel → Confirm) → My Agents shows enabled
  installation → agent detail test run returns real papers.
- **Actual:** All five specialists installed fresh via UI; duplicate install
  shows **Installed** with no duplicate; Research test run Passed with real
  2026 papers + DOI links. Evidence: stage1 installs JSON, MANUAL m06.
- **Status: Working.**

## Test 2 — My Agents: configure, persist, disable/enable, archive/restore

- **Journey:** Research Agent tools tab (attached tools checked first after
  fix), test run; QA Weather Scout: create via wizard → publish → install →
  test (Lahore live weather) → attach UUID tool (draft v2) → publish →
  update installation → UUID test Passed → archive → restore → enable →
  Lahore test Passed again.
- **Actual:** Config persisted across refresh (draft versioning explicit);
  disabled installation blocks test form; archive/restore verified.
  Evidence: stage6a–6f.
- **Status: Working.**

## Test 3 — Agent creation

- **Journey:** My Agents → Register agent wizard (name/category/purpose/
  instructions/tools with search) → draft detail → Publish → Install →
  Executions test run → appears in Workflow Studio agent-node select.
- **Actual:** "QA Weather Scout" (`agent_8bd00721485b4601`) created, tested
  (live Lahore weather after intent-scoping fix), used in marketplace attach
  flow; custom agents resolve in studio installation dropdown.
  Evidence: stage6c–6f, stage9.
- **Status: Working.** (LLM-assisted generation is planned, not implemented —
  see GROQ plan; manual creation is the current supported model.)

## Test 4 — Workflow Studio: create → save → refresh → reopen → execute → final answer

- **Journey:** Palette add (input/agent/tool/api/knowledge/condition/
  auditor/parallel/merge/output), drag connections (depends_on verified per
  node), configure (installation/task/documents/tool/params/condition/
  auditor/parallel ops), save, library validate, durable run, run detail
  with per-step inputs/outputs + Final answer panel; reload + reopen.
- **Actual:** Document Intelligence Pipeline (wrun_aa63bd7dedf73e61),
  Open-Meteo API Workflow (wrun_f8245f46be75ce31), Research
  (wrun_84ad2547bac672fc), Data Analysis (wrun_1dc3fca51356f8ab),
  Multi-Agent (wrun_e46c98bd96fd5b46), Agent Chain (wrun_75dec4148342b384),
  Branching (wrun_93e47b8a528a0e5f), Node Types (wrun_88e2f36415e26df4),
  Parallel (wrun_0d3bda96b80f382c) — all completed via UI with real outputs.
  Cyclic edge refused by editor; orphan graph rejected 422 by backend.
- **Status: Working.**

## Test 5 — API Marketplace: import → configure → execute → assign → reuse

- **Journey:** Catalog search (APIs.guru/Jentic) → Import → spec detail →
  params → Validate connection (HTTP 200) → Execute (live JSON) → Create
  tool → tool appears in Tool Catalog/agents/workflows.
- **Actual:** Open-Meteo spec `apispec_4dca974b491c54b1` connected; execute
  returned live forecast JSON; converted tool `wst_1722a209c137` executed as
  a workflow API node (live JSON in step output). Keyed-spec execution
  (meteosource) correctly refused without key/host.
  Evidence: stage5b–5f, stage9-C.
- **Status: Working** (credentialed specs: Blocked on real secrets).

## Test 6 — Multi-agent coordination

- **Journey:** Live Collaboration form → Coordinator decomposes → A2A
  handoffs to specialists → persisted messages → combined synthesis.
- **Actual:** Research+document (`coord_c7818224ab474e72`), research+SQL,
  GitHub (`coord_558d26a2515148fc`), T5 (`coord_269e445150b54a7e`), T6
  (`coord_119328edc6d146e9`) completed via UI; no-document-selection run
  correctly `partial`/`failed` with research preserved and document error
  event. Final synthesized answer panel + replay verified.
- **Status: Working.**

## Test 7 — Cross-module reuse

- **Journey:** Install agent → attach UUID tool in Tool Catalog (draft) →
  publish → update installation → agent test generates UUID; imported API
  tool → workflow API node; uploaded PDF → RAG + document agent + workflow
  knowledge/agent nodes; workflow-bound schedule → workflow run visible in
  Workflow Runs; executions feed Analytics (DB-reconciled) and Audit.
- **Actual:** All links executed in browser this cycle (stage8b/stage9/stage13).
- **Status: Working.**

## Test 8 — Failure handling

- **Journey:** Wrong-column data question; missing document selection;
  cyclic/orphan graphs; invalid registry endpoints; empty tool query;
  unanswerable document question; disabled agent.
- **Actual:** Each fails honestly with specific reasons (column does not
  exist + no substitution; document handoff error with partial findings
  preserved; 422 cycle/orphan errors; SSRF 422s; "Missing required
  parameter: query"; "does not directly answer" + closest passages;
  disabled installation hides test form). No false success observed.
- **Status: Working.**

## Answer-quality scenarios (exact prompts, §15 of gap report)

| Scenario | Result | Status |
|---|---|---|
| Research frameworks compared + recommendation | Papers + structured GitHub findings + metadata recommendation + caveat; follow-up compare from persisted context; reopen retains Answer+Findings | Partially Working |
| Sales dataset analysis | 240 records / 119,425.00 total / 497.60 avg / Epsilon Pump highest / Alpha Widget lowest / monthly bars — matches independent SQLite calculation | Working |
| Document summarize + phone question | Grounded summary with facts/dates; phone → explicit no-answer with closest passages | Working |
| GitHub orchestration ×5 | Five real repos with descriptions/stars/URLs | Working |
| Multi-agent research + comparison + recommendation | Coordinator handoffs + combined sections + recommendation | Working |
| Document vs official documentation | Document passages + research sections + caveat; research relevance weak for generic query | Partially Working |
