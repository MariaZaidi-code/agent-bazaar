# Unified workspace interface contract

Reconciled with the implemented app shell at I5. Existing palette/typography tokens in `premium.css` remain the source of truth; premium CSS + index.html local changes are preserved. No new framework; vanilla JS + Jinja2.

## Main navigation (implemented)

App shell `data-view`s (routes in `app/main.py`; labels in `index.html`):

1. **Dashboard** (`/`, `data-view="dashboard"`) — task composer, workspace overview, recent activity.
2. **Provider Marketplace** (`/marketplace`, `data-view="marketplace"`) — actual provider/tool catalogue (distinct from Agent Marketplace).
3. **Agent Marketplace** (`/agent-marketplace`, `data-view="agent-marketplace"`) — published agents, search/filters, details, install.
4. **My Agents** (`/agents`, `data-view="agents"`).
5. **Workflows** (`/workflows`, `data-view="workflows"`).
6. **Execution Center** (`/runs`, `data-view="runs"`); plus `data-view="monitor"` monitoring.
7. **Trust Center** (`/library`, `data-view="library"`).
8. **Documents** (`/documents`, `data-view="documents"`).
9. **Docs** (`data-view="docs"`) + **Help** (`/help`, `data-view="help"`).
10. **Settings** (`/settings`, `data-view="settings"`).
11. **Analytics** (`/analytics`, `data-view="analytics"`).
12. **Admin** (`/admin`, `data-view="admin"`, authorized admins only).
13. **Ontology Governance** (`/ontology-governance`, separate read-only page); **NVIDIA** mandatory; read-only. 
14. **Ontology Explorer** — ontology data via `GET /api/ontology` (+ `/api/ontology/*` read-only); no separate `data-view`.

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
