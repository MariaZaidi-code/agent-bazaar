# AgentBazaar — Product Definition

**Status:** Authoritative product specification (2026-12-13) · **Companion docs:**
`AGENTBAZAAR_SYSTEM_INTEGRATION_MAP.md`, `PRODUCT_IMPLEMENTATION_TODO.md`,
`PRODUCT_ACCEPTANCE_TESTS.md`, `FINAL_PRODUCT_VERIFICATION_REPORT.md`,
`GROQ_AGENT_CREATION_IMPLEMENTATION_PLAN.md`.

## 1. What AgentBazaar is

AgentBazaar is an **ontology-driven, evidence-based multi-agent platform**:
users discover and manage AI agents, connect tools and APIs, coordinate
agents, build executable workflows, and obtain meaningful answers to
natural-language requests. Every result carries provenance (live / cached /
fixture / local), every execution is persisted and inspectable, and the
ontology governs discovery, compatibility, and delegation.

AgentBazaar is **not** a static agent directory, a chatbot collection, a
decorative DAG editor, an API-docs viewer, a monitoring-only dashboard, a
CRUD-screen collection, an n8n clone, or a visualization-only A2A demo.
The central product rule: **the user's answer is the primary output;
workflows, DAGs, agents, and A2A explain how it was produced.**

## 2. Personas

| Persona | Goal | Primary surfaces | Success looks like | Failure handling |
|---|---|---|---|---|
| Individual user | "Do this task for me" | Dashboard, Marketplace, Executions | Submit NL request → answer panel with findings + follow-up | Honest failed/partial with specific missing input or unsupported note |
| Developer | Build/configure agents, connect APIs, test integrations | My Agents wizard, API Marketplace, Tool Catalog, Provider Catalog | Created agent with real tools, test-run passes, reusable in workflows | Validation names unknown tools/inputs before save |
| Workflow builder | Compose reusable DAGs | Workflow Studio, Schedules, Execution Center | Saved workflow reopens, executes end-to-end, final answer persisted | Failing node named; downstream recorded `blocked` |
| Platform administrator | Govern agents, credentials, ontology, trust, health | Admin, Trust Center, Ontology Explorer, Audit, Monitoring, API Keys | Evidence-backed trust, audited mutations, SHACL/auditor-gated ontology promotion | Admin-gated routes enforced server-side; refusals carry reasons |

## 3. Capability pillars

1. **Agent marketplace & lifecycle** — discover (search/NL/filter/compare),
   inspect contracts, install with dependency check, configure, validate,
   test, execute, disable/archive/restore/uninstall.
2. **Execution & collaboration** — bounded installation runs; coordinator
   A2A handoffs with persisted task/handoff/result messages; synthesis with
   per-specialist sections and partial-completion disclosure.
3. **Visual workflow orchestration** — Rete studio; input/agent/tool/api/
   knowledge/condition/auditor/parallel/merge/output nodes; LangGraph
   engine (authoritative); durable runs with checkpoints/approval/replay.
4. **API & tool integration** — APIs.guru/Jentic catalog search, OpenAPI
   import (definition ≠ connection ≠ tool), credential validation, live
   execution, conversion to reusable workspace tools.
5. **Ontology governance** — 214 concepts / 85 capabilities; retriever with
   governed synonyms influences planning/discovery; proposals follow
   Adapter → Normalization → Mapper → SHACL → Auditor → Human Review →
   Promotion. No bypass, no fabricated approvals.

## 4. Module specifications (summary; acceptance detail in PRODUCT_ACCEPTANCE_TESTS.md)

### Agent Marketplace
Purpose: discover executable agents. Every listing shows identity,
capabilities, tools/providers, requirements, trust evidence, version, and
install state from the real registry — descriptions match backend functions.
Install opens a dependency-checked confirmation and guides the user to
configure → validate → test. Empty/zero-evidence states are explicit.

### My Agents
Operational workspace per installed agent: Overview (identity/status/
readiness), Capabilities (with schemas), Tools & configuration (tool
attachment via draft versions, default documents), Executions (test form +
history with outputs), Communication, Logs & health. Lifecycle: create
(wizard) → publish → install → configure → enable/disable → test → execute
→ archive/restore → uninstall. Disabled installations cannot execute.

### Agent Creation
Wizard captures name/purpose/instructions/tool selection against the real
catalogue (unknown tools rejected, max 30). Created agents persist as
drafts, publish, install, test, and appear as Workflow Studio nodes through
the *same* bounded execution path. (LLM-assisted generation is planned —
see `GROQ_AGENT_CREATION_IMPLEMENTATION_PLAN.md` — not yet implemented.)

### API Marketplace + Tool Catalog
Catalog search (APIs.guru/Jentic), spec import by URL, operation/schemata
inspection, credential save (encrypted, masked), connection validation,
live execution with inspectable responses, conversion to workspace tools.
Converted tools join the same registry used by agents and workflow API
nodes. Provider/tool health distinguishes tested from not-tested.

### Documents & RAG
Upload PDF/DOCX/XLSX/TXT/MD/JSON with extraction + chunking + TF-IDF index;
workspace isolation enforced; chunks inspectable; delete verified. RAG
workspace shows scored chunks + ontology matches and generates grounded
answers with source references; zero-hit queries state no chunks matched.

### Workflow Studio
Palette-created DAGs with drag connections, per-node config (installation,
task, documents, tool+params, knowledge query, condition, auditor,
parallel ops), backend validation on save (types, configs, cycles,
disconnected steps), sync + durable execution, per-node input/output
inspection, blocked-step records on failure, final-answer panel.

### Schedules
Task-text schedules (hourly/daily/weekly) and workflow-bound schedules;
create/edit(cadence/task/workflow)/pause/resume/run-now/delete; run-now and
due runs persist real executions (tasks or workflow runs).

### Execution Center
Unified task + workflow history: search/filter, status, answer-first
detail with Findings & Evidence, DAG, trace timeline, communication graph
and messages, candidate tools.

### Live Agent Collaboration
Persisted A2A graph per execution: participants, task/handoff/result/error
messages with correlation IDs, replay from recorded messages, final
synthesized answer panel. Coordinator form delegates real sub-goals.

### Ontology Explorer
Stats (concepts/capabilities/units/SHACL), graph explorer with focus
neighborhoods, substring concept index + inspector (parents/children/
fields/impact), governed lifecycle counters, NVIDIA generation dialog.
Semantic resolution for requests happens in planning/discovery, which the
explorer visualizes.

### Trust / Evaluations / Audit / Monitoring / Analytics
Trust scores derive from recorded evidence (auditor verify endpoints;
non-audited tools honestly report `not_audited`). Evaluation suites run
fresh in-browser and regenerate reports under `reports/`. Audit records
mutations without secret values. Monitoring shows real counters. Analytics
reconciles with the traces DB.

### Settings, Admin, API Keys
Workspace settings persist (theme API-confirmed), sign-in/out works,
role gates enforced server-side. Member management UI does not exist yet
(documented gap). API keys: save/rotate/revoke with masked previews only;
rotation preserves the selected provider.

## 5. Non-negotiable product rules

- No fake execution, fabricated A2A messages, hardcoded answers, or mock
  data presented as real in any module.
- Fixture/cached/live provenance is disclosed wherever results are shown.
- A capability is advertised only if a registered implementation can execute it.
- LLM-generated content (when enabled) proposes configuration; execution
  always goes through registered tools with validated outputs.
- Ontology promotion never bypasses SHACL → Auditor → Human Review.
- Credentials live server-side only; browser sees masked previews at most.
- Every control performs its real backend action or is removed/documented.
