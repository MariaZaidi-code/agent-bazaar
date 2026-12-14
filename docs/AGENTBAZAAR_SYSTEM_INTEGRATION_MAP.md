# AgentBazaar — System Integration Map

How resources move between modules, with the actual backend contracts and
persisted identifiers behind each relationship (verified 2026-12-13).

## Relationship matrix

| Resource | Reusable in | Backend contract / identifier | Verified |
|---|---|---|---|
| Marketplace agent | My Agents, Dashboard, Workflow Studio | `agent_id` + published `version_id`; install creates `installation_id` (`POST /api/agents/{id}/install`) | Yes — fresh installs in QA workspace, studio node select |
| Installed agent | Dashboard tasks (bounded `allowed_tool_ids`), executions, workflows, coordinator specialists | `installation_id`; runs via `POST /api/installations/{id}/runs`; attribution via `agent.run` audit `<agent_id>:<task_id>` | Yes |
| Custom agent | My Agents, Marketplace (when published), Workflow Studio | Wizard/POST `/api/agents` draft → publish → install; same bounded path | Yes — QA Weather Scout lifecycle |
| API operation (imported) | Tool Catalog (converted), agents (Attach), workflows (API node) | `spec_id` (`/api/api-specs`); conversion creates `wst_<id>` workspace tool + `openapi:<spec>:<op>` tool; registry entry appears in tool graph | Yes — Open-Meteo journey |
| Tool | Compatible agents, workflow tool/api nodes | `tool_id` in `app/data/tools.json` registry / graph; capability contract (inputs/outputs) in ontology | Yes — Attach→draft→publish→run; API node execution |
| Document | RAG, document agents, workflows (knowledge/agent nodes), coordinator | `document_id` scoped by owner+workspace; chunks in documents DB; `document_ids` passed on runs | Yes — upload→chunks→RAG→agent→workflow |
| Ontology capability | Planning, discovery ranking, workflow validation, A2A routing | Capability IDs (85) in ontology graph; planner SQL/research/doc triggers resolve to these; retriever synonyms from governed SKOS labels | Yes — planner + marketplace discovery (chips ranking imperfection tracked) |
| Workflow | Dashboard (run dialog), Execution Center, Schedules | `workflow_id` + `version_id`; runs `wrun_<id>` via sync or durable routes; schedule `workflow_id` binding | Yes — incl. schedule-bound run |
| A2A execution | Live Collaboration, Execution Center, audit | Coordinator `coord_<id>` task; broker history persisted via `traces.log_message`; correlation IDs link task/handoff/result | Yes — success + partial scenarios |
| Execution result | Dashboard answer panel, Executions, Analytics, Evaluations | `task_id` in traces DB (`task_results`); analytics aggregates owner-scoped rows; evaluations replay/score chains | Yes — counts reconcile exactly |
| Trust evidence | Marketplace/agent detail, Trust Center, Monitoring | Provider trust rows from calls/probes/auditor; `/api/auditor/verify/{tool_id}` assessments; `not_audited` honest state | Yes |
| Credential | Provider execution paths | Encrypted server-side (`api_keys` table), masked previews; provider calls resolve key server-side | Save/rotate/revoke verified; live credentialed call blocked on real secret |

## Data-flow chains (verified end-to-end in browser)

1. **Request → answer:** Dashboard composer → `POST /api/tasks` → planner
   (ontology triggers) → candidate ranking (retriever + trust) → bounded
   provider execution → `_synthesize_answer` (per-capability sections,
   cross-step comparison, provenance disclosure) → traces DB → dashboard
   answer panel / execution detail / follow-up with `follow_up_task_id`.
2. **Agent lifecycle:** Marketplace card → install-check
   (`GET /api/marketplace/agents/{id}/install-check`) → install →
   My Agents detail (readiness, tools, test) → bounded run →
   `agent.run` audit + trace task → agent-runs/messages attribution.
3. **API reuse:** catalog search → import (`spec_id`, state `imported`) →
   validate (state `connected`) → execute (live response) → convert
   (`wst_<id>` tool) → Attach to agent draft or API workflow node → run.
4. **Workflow:** Studio canvas → save (validated graph, `version_id`) →
   sync/durable run (`wrun_<id>`, LangGraph `run_workflow_graph` →
   shared `execute_node`) → per-step persisted inputs/outputs (blocked
   records on failure) → final output → run detail + schedules binding.
5. **Document knowledge:** upload → extract/chunk/index (`document_id`) →
   RAG retrieval → grounded answer (citations) → document-agent runs with
   `document_ids` → workflow knowledge/agent nodes.
6. **Multi-agent:** collab form → `POST /api/coordinator/run` → planner
   sub-goals → broker routes to specialist registry agents → specialist
   bounded runs → persisted messages → combined synthesis (partial-aware).
7. **Ontology governance:** NVIDIA generate → adapter → normalization →
   mapper → SHACL → auditor → human review → promotion (existing pipeline;
   live generation currently refused 503 until configured).

## Identity & persistence keys

Workspaces (`ws_…`) scope every resource; users (`user_…`) own agents,
documents, keys, schedules. Agents (`agent_…`), installations (`inst_…`),
specs (`apispec_…`), tools (`tool_id` / `wst_…`), documents (`doc_…`),
workflows (`wfg_…`/`wfv_…`), runs (`wrun_…`), tasks (`task_…`),
coordinations (`coord_…`), schedules (`sched_…`) all persist in SQLite
under `data/runtime/` (platform/traces/documents/trust/cache DBs).
