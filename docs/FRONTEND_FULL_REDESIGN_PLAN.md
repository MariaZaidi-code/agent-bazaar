# AgentBazaar Frontend Full Redesign Plan

Status: **Gate 0 approved baseline → execution plan** · Date: 2026-12-13
Scope: every page **except Dashboard and Workflow Studio**, which are frozen visual references.
Companion docs: `PRODUCT_RECOVERY_AUDIT.md` (current state), `PRODUCT_RECOVERY_TODO.md` (tracking),
`PRODUCT_RECOVERY_VERIFICATION.md` (evidence).

---

## 1. Design direction

### 1.1 Palette (authoritative)

| Token | Value | Purpose |
|---|---|---|
| `--bg` | `#F5F5F2` | Main background |
| `--surface` | `#FFFFFF` | Main surfaces / panels |
| `--text` | `#202522` | Primary text |
| `--text-2` | `#68716C` | Secondary text / metadata |
| `--sidebar` | `#203B2F` | Sidebar |
| `--forest` | `#425C4C` | Identity, primary actions |
| `--muted-green` | `#718B78` | Accents, secondary emphasis |
| `--soft-green` | `#EAF0EB` | Tinted backgrounds, selected states |
| `--border` | `#E5E7E2` | Borders / dividers |
| `--neutral` | `#EFF0EC` | Neutral surfaces, table stripes, inputs |

Rules: forest green establishes identity and marks important actions; neutral surfaces carry structure.
No all-green pages. Status colors (success/warn/fail) remain semantic and scarce.

### 1.2 Typography

- Page title: 22–24 px / 700 · Section heading: 15–16 px / 650 · Body: 14 px / 1.55 ·
  Metadata: 12–13 px / 500 · Labels never below 12 px.
- One family stack already in use (system UI stack) — no new font dependencies.
- Consistent vertical rhythm: 4/8/12/16/24/32 px scale.

### 1.3 Icons

- Approved approach: **inline SVG sprite** (`<symbol>` defs + `<use>`), CSP-safe, no CDN/font deps.
- Replaces Unicode glyphs (`⌂ ▦ ◈ ✦ ⇢ ⌘ ⚒ ◎ ◈ …`) across sidebar, buttons, empty states, status rows.
- 16 px default / 20 px in nav / 24–28 px in empty states; `currentColor` stroke/fill; 1.75 stroke width.

### 1.4 Shared component kit (Phase 0 deliverables)

`page-header` (title + subtitle + actions), `breadcrumb`, `btn` (primary/subtle/ghost + sizes),
`search-bar`, `filter-chip-row`, `table`/`table-wrap`, `compact-list`/`row`,
`status`/`pill`/`tag`, `tabs`, `field`/`input`/`select`/`textarea`,
`drawer`, `modal`, `empty-state`, `skeleton` (loading), `error-state`, `toast`,
`exec-indicator` (live run state). Each page composes these with its own hierarchy — no copy-paste divergence.

## 2. Frozen references

- **Dashboard** (`pages.css` pres layer, `dash2-*` classes, `app.js` dash renderers) — no markup/style/behavior changes.
- **Workflow Studio** (`studio-*`, DAG canvas, run detail) — no changes; Workflow Runs page gets **token alignment only**.
- Visual regression suite (`tests/test_visual.py`, `DIFF_LIMIT=0.006`) guards both; baselines may only be
  refreshed with explicit justification tied to a redesigned (non-frozen) page.

## 3. Phase plan → gates

| Phase | Content | Gate | Key verification |
|---|---|---|---|
| 0 | Tokens (CSS custom properties in `design.css`/`styles.css`), shared component classes, SVG sprite in `index.html`, icon helper in `app.js` | 2 | Bundle budget OK; no visual diff on frozen pages; Vitest pass |
| 1 | Agent Marketplace, My Agents, Agent Creation, Documents & Knowledge, RAG Workspace | 3 | Browser journeys A (create agent) and E (document intelligence) + screenshots |
| 2 | Execution Center (+detail), Live Collaboration, Schedules (+workflow-run detail token pass) | 4 | Journey C/D live execution, SSE graph, schedule CRUD in browser |
| 3 | API Marketplace (+provider detail redesign: compact, useful), Provider Catalog, Tool Catalog, External Registries, Skills | 5 | Journey B (connect API → operation → agent) ; consolidation executed |
| 4 | Trust, Evaluations, Monitoring, Analytics, Audit, Settings, API Keys, Administration, Approvals, Help/Docs | 6 | Distinct hierarchies; journey F failure states; key rotation UX |
| 5 | Full regression + acceptance pass | 7 | All journeys A–F, all resolutions, full test counts sealed |

Each phase ends with: pytest subset + Vitest + bundle budget + `node --check` + browser run at
1366×768 / 1440×900 / 1536×864 / 1920×1080 (overflow, clipping, overlap checks) + screenshots
into `qa-browser/` + console/network error scan.

## 4. Page specifications (non-frozen)

### Agent Marketplace (Gate 3)
Premium discovery: search bar (name + natural-language), single filter-chip row (category, capability,
trust, installed), category rail, agent cards with **what it does / capabilities / compatibility / trust
score / install status**, compact list toggle, detail view with install + inspect actions.
No crowded filter stacks, no giant decorative cards.

### My Agents (Gate 3)
Operational table/rows: name, status, provider·model, capabilities, connected tools, last run.
Row → detail with config editing, tool attachment, test runner, execution history,
enable/disable, archive/restore. Draft vs validated-executable clearly distinguished.

### Agent Creation (Gate 3)
Guided stepper: describe → Groq config generation → instructions/model review → tools → schemas →
capability validation → test run → save → install. Draft badge until validation passes.

### Documents & Knowledge (Gate 3)
Workspace grid/list: upload (dropzone **clipping fixed**), indexing status, search, chunk inspector,
details drawer, delete with permission handling, provenance badges.

### RAG Workspace (Gate 3)
Chat column + evidence inspector column: citations, retrieved chunks, final answer side-by-side;
multi-document attribution improved where feasible (D-09 known limit otherwise disclosed).

### Execution Center (Gate 4)
Detail order: ① final answer ② findings/output ③ status ④ agent/tool activity ⑤ DAG+trace
⑥ A2A messages ⑦ logs/errors. Remove decorative collaboration graphics that duplicate real info.

### Live Collaboration (Gate 4)
Reuse dashboard radial language, richer: participant list, actual message paths, event timeline,
selection linking graph↔messages. Only real SSE/API messages.

### Schedules (Gate 4)
Timeline + form already functional (create/edit/pause/resume/run-now tested) — restyle to system:
clear cadence, next-run, bound workflow, enable state.

### Catalogue group (Gate 5)
- API Marketplace: provider list → **compact provider detail**: what it offers, operations table,
  credential state (server-side), test-operation console, "attach to agent / use in workflow" reuse actions.
- Consolidation decision (KEEP/MERGE/REMOVE/FIX): Provider Catalog + Tool Catalog + Skills +
  External Registries are near-duplicate discovery surfaces → merge into the API Marketplace
  tabs/sections where possible without removing backend functionality; External Registries keeps its
  distinct A2A registration purpose (KEEP) but shares the shell.

### Operations group (Gate 6)
Trust (verification/provenance), Evaluations (suites→runs→reports, add groundedness scoring),
Monitoring (health/failures), Analytics (usage trends), Audit (mutation/security trail) — five
distinct hierarchies, no repeated metric cards. Settings/API Keys/Administration share one
configuration shell with sections; secrets never re-displayed.

## 5. Navigation consolidation (target end-state)

| Decision | Target |
|---|---|
| KEEP | Dashboard, My Agents, Agent Marketplace, Workflow Studio, API Marketplace, Documents, RAG, Execution Center, Collaboration, Schedules, Trust, Evaluations, Monitoring, Analytics, Audit, Settings, API Keys, Administration |
| MERGE | Provider Catalog + Tool Catalog → API Marketplace sections; Skills Marketplace → Marketplace (skills tab) |
| REMOVE (nav only) | External Registries → becomes an API Marketplace section OR stays as compact A2A page (decided at Gate 5 by content distinctness); Ontology already removed |
| FIX | `/registries` typed-URL alias; workflow-runs token pass; approvals/help/docs reachable from Settings/Help |
| unchanged | Backend services, stored data, and API surfaces are never removed because a nav entry merges |

## 6. CSS cleanup strategy

1. `design.css`/`styles.css` become the token + primitive source (Phase 0).
2. Each migrated page: write new scoped block (`.<page>-v2` or page-root class), **delete** that page's
   historical direction blocks from `pages.css` in the same change — no stacking.
3. `!important` count trends down every gate (baseline 614); frozen blocks exempt and untouched.
4. Legacy `heading()`, `console2`, `stat-cards` helpers stay until their last consumer migrates.

## 7. Constraints (hard)

CSP `script-src 'self'` (no inline styles; CSSOM `hydrate()` for dynamic geometry) · bundle budget script
unmodified · `DIFF_LIMIT=0.006` unmodified · no framework rewrite · no duplicate registries/engines ·
no mock/fabricated data · no secret exposure · no destructive git · no commit/push without permission ·
reduced-motion respected · subtle, meaningful animation only.

## 8. Open decisions (defaults applied unless overridden)

1. Icon sprite: **inline SVG sprite** (approved in brief) — default applied.
2. Ontology: **stays internal** (nav-hidden) — default applied.
3. Workflow Runs: **token alignment only** — default applied.
4. Density: **comfortable desktop density** (compact tables, generous page headers) — default applied.
5. Evidence path: `C:\Users\Go\AppData\Local\Temp\opencode\qa-browser\` — default applied.

## 9. Post-Gate-7 roadmap — "AI Agent Operating Platform" (user vision, recorded not built)

Recorded from the product-vision brief (2026-12-13). **Not part of Gates 0–7** — the brief's own
first rule applies: *make the existing agent → workflow → answer journey reliable before adding
pages* (that work is tracked as UD-1…UD-6 in `PRODUCT_RECOVERY_TODO.md`). Sequencing below is the
vision document's own roadmap; build order after Gate 7 starts at Phase 1 items still open.

**Phase 1 — make the core platform work** (partially delivered by Gates 0–7 + UD fixes):
Groq integration ✓ · executable agents ✓ · working tools ✓ · reliable DAG data transfer ✓ (UD-3/4/5) ·
real A2A communication ✓ (G1-7) · final answer generation ✓. Still open: credentialed legs (blocked
without secrets), gateway workers.

**Phase 2 — make agents useful:** Agent Skills (executable, testable, reusable across agents) ·
GitHub Agent Importer (fetch repo → inspect README/deps/source → detect entry point & LLM deps →
integration proposal → map to agent contract → security/compatibility checks → human approval →
import as agent/skill; **never execute arbitrary repo code on the host** — sandbox + permissions) ·
persistent agent memory (conversation / task / knowledge, workspace-owned, user-controlled retention) ·
agent testing & evaluation (expected outputs, model comparison, task + tool-call success, hallucination
checks, version comparison) · agent versioning with rollback.

**Phase 3 — make it practical:** real integrations exposing attachable operations (GitHub, Gmail,
Drive, Slack, Postgres, Notion, Sheets, web search) · human approval & autonomy controls (approval
queue, risk classes, action previews, permission policies, limits, history, cancel) · schedules &
event triggers that run **real executions** (cron, webhooks, retries, history) · Workflow Marketplace
(publish/discover/import/run whole workflows) · Agent Teams (roles, shared context, delegation,
coordinator).

**Phase 4 — production-ready:** cost & resource tracking (tokens, $, duration, per-agent budgets) ·
permission policies · execution replay/debugger · monitoring & reliability · publishing & sharing.

**Three recommended differentiators** (build on existing marketplace/runtime/A2A — no parallel
systems): GitHub Agent Importer · reusable Agent Skills · reliable Agent Teams execution.
Capability-ecosystem contract for every capability: inputs, outputs, permissions, dependencies,
execution method, error handling, version — with NVIDIA Auto Ontology governing discovery and
compatibility *behind the scenes* (Adapter → Normalization → Mapper → SHACL → Auditor → Human
Review → Promotion; never user-facing).

**Explicitly NOT to add:** another metrics dashboard · a duplicate catalogue · a second no-code
builder beside Workflow Studio · decorative chat · sample agents that cannot execute · token/speculative
features · a social feed · placeholder-only integrations.
