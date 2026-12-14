# AgentBazaar UI Redesign TODO

**Created:** 2026-12-13 · **Baseline:** `qa-browser/ui-before/*.png` (23 pages @1440×900) ·
**Target palette:** bg `#F5F5F2`, surface `#FFFFFF`, ink `#202522`, secondary `#68716C`,
accent `#425C4C`, secondary accent `#718B78`, soft `#EAF0EB`, graphite `#29312D`,
border `#E5E7E2`, muted surface `#EFF0EC`.
**Constraint:** CSS/template layer only (`pages.css` final redesign layer + sidebar default state);
no framework change, no JS logic changes except where noted; all controls keep real actions.

Status key: `[ ]` todo · `[~]` in progress · `[x]` implemented + screenshot-verified · `[!]` blocked

## Global shell

| ID | Problem (from audit screenshots) | Intended change | Status |
|---|---|---|---|
| U1 | Most nav groups collapsed by default — pages undiscoverable | All groups expanded by default in `index.html` (scrollable nav from sidebar fix makes this safe) | [x] |
| U2 | Brand mark uses gradient + glow shadow | Flat forest mark, no glow | [x] |
| U3 | Eyebrow labels indigo (`#8f9dff`) | Secondary-green small-caps eyebrows everywhere | [x] |
| U4 | Headings weight 800, oversized | 26px / 650 headings, tight tracking | [x] |
| U5 | Focus states inconsistent/absent | Global `:focus-visible` emerald ring | [x] |
| U6 | Animations: only sidebar slide + DAG edge flow | Page-enter fade/slide, panel hover lift, modal fade, toast slide-in; all reduced-motion gated | [x] |

## Per page

| ID | Page | Current problems | Intended layout/components | Preserve | Status |
|---|---|---|---|---|---|
| U7 | Dashboard | Old greeting/stat-card composition did not match the `pres.docx` reference | Replaced with reference composition: hero “Your agents. Your workflows. One workspace.”, textarea composer with document picker + server-configured LLM provider/model display (`/api/health` `llm_provider`/`llm_model`, disabled), example prompts, quick actions, My Agents (real installations), Recent Workflows (actual latest-run status/time), Live Agent Activity (real persisted A2A messages over existing SSE + replay packets + timeline), Latest Results (full task answers fetched by id); Ontology removed from sidebar/dashboard nav (route retained) | Submit/follow-up/replay/SSE flows preserved | [x] |
| U8 | Agent Marketplace | Teal gradient card headers, indigo meta text, blank first category chip, chip wrap ragged | Flat soft-green card headers, graphite badges, muted meta, labelled All chip | Search/filter/compare/install flows | [x] |
| U9 | My Agents | Dense rows (acceptable), status pills inconsistent | Status pill system + row hover lift | Lifecycle actions | [x] |
| U10 | API Marketplace | Provider rows plain; spec panel plain | Hover lift rows, mono operation paths, result panel elevation | Search/import/validate/execute flows | [x] |
| U11 | Provider Catalog | 100% for untested providers | Tested-aware health (done in prior pass) + table polish | Configure/verify | [x] |
| U12 | Tool Catalog | Card % for untested tools | "not tested" labels (done) + meter polish | Inspect/verify/attach | [x] |
| U13 | External Registries | Plain cards | Provenance pills + hover | Register/verify flows | [x] |
| U14 | Documents | Upload dropzone plain | Dashed forest dropzone, stage chips polish | Upload/chunks/delete | [x] |
| U15 | RAG Workspace | Chat bubbles plain; answer panel plain | Answer panel accent + source chips | Retrieval/generate flows | [x] |
| U16 | Workflow Studio | Purple palette icons (palette violation), pale recent-run text, plain canvas | Forest/grey palette icons per type, dot-grid canvas, node left-accent by type via kind label, readable recent runs | Add/connect/configure/save/run (all verified) | [x] |
| U17 | Schedules | Rows plain | Status pills + hover; workflow pill exists | Pause/edit/run-now/delete | [x] |
| U18 | Execution Center | Table plain | Findings section styling, table polish | Search/filter/detail | [x] |
| U19 | Live Collaboration | Oversized dark metric blocks; documents multi-select renders as tall raw box | White compact stat cards with forest numerals; compact multi-select; final-answer panel accent | Coordinator/replay/graph | [x] |
| U20 | Ontology Explorer | Graph sparse; inspector plain | Graph panel elevation, inspector key-value polish, lifecycle stepper chips | Filter/focus/generate | [x] |
| U21 | Trust Center | Plain stat cards | Evidence rows + pills polish | Verify refresh | [x] |
| U22 | Evaluations | Plain report layout | Metric tiles compact, suite chips active state | Run suites/select reports | [x] |
| U23 | Audit Logs | Plain rows | Mono action labels, hover rows | List (read-only) | [x] |
| U24 | Monitoring | Metric table dense | Table polish + status pills | Metrics display | [x] |
| U25 | Analytics | Plain bars | Bar labels/values polish, compact stats | Charts from real data | [x] |
| U26 | Settings & Admin | Rail rows plain | Rail active state, switch polish | Tabs/save/sign-out | [x] |
| U27 | API Keys | Plain table/form | Masked value mono, provider select preserved (done) | Save/rotate/revoke | [x] |
| U28 | Skills | Empty state plain | Empty-state iconography polish | Empty catalogue honesty | [x] |

## Verification

| ID | Check | Status |
|---|---|---|
| V1 | Before screenshots (23 pages @1440) | [x] `ui-before/` |
| V2 | After screenshots all pages @1440 + spot 1366/1536/1920 overflow | [x] |
| V3 | Visual regression baselines refreshed + suite passes at DIFF_LIMIT 0.006 | [x] refreshed for the pres.docx dashboard/sidebar pass; suite passes |
| V4 | Vitest + JS syntax + bundle budget + premium-shell tests | [x] |
| V5 | Full pytest fresh run | [ ] |
