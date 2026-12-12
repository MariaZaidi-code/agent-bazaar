# Unified workspace interface contract

Reconciled with the implemented app shell at I5. Existing palette/typography tokens in `premium.css` remain the source of truth; premium CSS + index.html local changes are preserved. No new framework; vanilla JS + Jinja2.

## Main navigation (implemented)

Sidebar has six top-level sections (seven for workspace admins); each section
page carries a tab row (`section_tabs.html`) linking its subpages. Global
search remains the Ctrl+K palette.

1. **Dashboard** (`/dashboard`, `data-view="dashboard"`) — task composer, workspace overview, recent activity. Subpages: **Tasks** (`/tasks`), **Help** (`/help`).
2. **Marketplace** (`/marketplace`, `data-view="marketplace"`) - actual provider/tool catalogue (distinct from Agent Marketplace). Subpage: **Agent Marketplace** (`/agent-marketplace`, `data-view="agent-marketplace"`) - published agents, search/filters, details, install. Subpage: **Skills** (`/skills`, `data-view="skills"`) - skills marketplace; discover, install, version, manage reusable instruction skills; create agent drafts.
3. **Build** (`/workflows`, `data-view="workflows"`). Subpages: **My Agents** (`/agents` + `/my-agents`, `data-view="agents"`), **Execution Center** (`/runs`, `data-view="runs"`).
4. **Knowledge** (`/ontology`, `data-view="ontology"` — Ontology Explorer via `GET /api/ontology` + `/api/ontology/*` read-only). Subpages: **Ontology Governance** (`/ontology-governance`, `data-view="ontology-governance"`, integrated read-only view in `views/governance.js`; NVIDIA mandatory), **Trust Center** (`/library` + `/trust`, `data-view="library"`), **Documents** (`/documents`), **Documentation** (`/docs`).
5. **Operate** (`/monitor`, `data-view="monitor"`). Subpage: **Analytics** (`/analytics`).
6. **Administration** (`/settings`, `data-view="settings"`). Subpage: **Admin** (`/admin`, `data-view="admin"`, authorized admins only; tab hidden for non-admins).

Admin-related navigation shown only to authorized administrators; inaccessible pages are not shown as functional. Each item opens a real route or a clearly labeled under-construction state. **No dead buttons; every visible control has real backing.**

**Correction vs prior contract (Gate-0):** the previous 10-item list ("Overview; Agent Marketplace; My Agents; Agent Studio; Workflows; Execution Center; Analytics; Integrations; Knowledge & Data; Settings") did not match implemented nav. Actual labels are those above; **Agent Studio**, **Integrations**, and **Knowledge & Data** as nav items are **not** implemented — provider credentials live in **Settings**/API keys, knowledge in **Documents** + Trust Center, agent creation in **My Agents**. (If Agent Studio/Integrations/Knowledge pages are desired, they're Phase 6 work requiring authorization.)

## Interaction rules

- Prefer task language: "Find an agent", "Add to workspace", "Run agent", "View run details". Connect provider credentials in Settings (write-only secrets; never displayed). Explain "capability", "version", and "workflow" inline the first time they appear.
- A marketplace card says what problem the agent solves, what it needs, and what output it returns. Rating and usage values appear only when backed by real records. No fabricated trust scores/metrics. (Provider Marketplace shows provider truth; Agent Marketplace shows agent truth.)
- Installation previews permissions before confirmation; afterward show setup state and a concrete next action. Uninstall/remove uses supported backend; no fake success.
- Workflow builder uses a readable list/graph with clear inputs, outputs, dependency and error behavior; DAG validation + cycle detection results shown; non-canvas fallback for keyboard and narrow screens. Invalid connections/cycles rejected.
- Run detail presents status, result, steps/events, tools and knowledge used, timing, and actionable errors. Redact secret values. No fabricated traces. (Current run model: `workflow_runs` + `task_results` + `trace_events`.)
- Forms preserve user input on validation failure. Empty/loading/success/failure/permission states are explicit and screen-reader accessible. Every list has meaningful empty/loading/error states. Destructive operations require confirmation. Failed/offline backend communicated; never show success when unreachable.
- Global search covers supported resources with real backend results; no fake search. Notifications only if backed by real functionality.
- **Read-only ontology:** governance/ontology surfaces cannot promote or change ontology records; promotion requires Mapper + SHACL + Auditor + human review on backend. No KG writes from frontend. **NVIDIA** mandatory; no generic-LLM fallback.
- I1: verified discovery providers promoted into ProviderRegistry; staged records reviewable. I2: registration/lifecycle honest; no fake provider execution. Sample `agent_weather_guide` public sample data. **410** retired fake-success routes.

## Visual and responsive contract

Use the existing palette and typography tokens in `premium.css`; consolidate duplicate one-off styles as pages are migrated. Maintain clear contrast, visible focus, semantic headings, 44px touch targets, responsive single-column behavior on small screens. Mobile: collapsible sidebar/drawer, responsive tables, stacked detail, usable graph, no overflow. Avoid dashboard metrics without a source endpoint. No novel/orange/neon theme introduction. 

## Completion evidence

UI changes require green full test suite + frontend utility tests, `node --check` on all shipped JS, bundle budgets unchanged (`scripts/check_bundle_budget.py` = 0), no console errors, no dead buttons, no fake data, responsive + accessible states, no regression. See `docs/requirements-traceability.md` "Completion-evidence criteria".
