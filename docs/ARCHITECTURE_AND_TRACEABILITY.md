# AgentBazaar — Architecture, Reuse Register & Traceability

Date: 2026-12-10 · Branch: `maria` (uncommitted working tree; no commit/push per instruction)

## 1. Architecture (authoritative, preserved)

One FastAPI app (`app/main.py`), Jinja2 shell + vanilla JS (`app/web/static/agentbazaar/` premium shell, the user-provided ChatGPT frontend, integrated — not a rewrite), SQLite via `PlatformStore` (`app/platform.py`), in-process agents (`app/agents/client.py` ClientAgent coordinating planner/mapper/retriever/broker/auditor functions from `app/services.py`), provider/tool registries (158 tools), MCP (`app/mcp/`), A2A (built-in role agents + gateway workers), NVIDIA Auto Ontology governance (mandatory chain, no fallback), SHACL validation, trust/audit/tracing (`app/core/tracing.py`, `app/core/message_bus.py`).

Key flows:
- **Task execution:** HTTP → ClientAgent → planner (subgoals + dependencies) → mapper (ontology concepts/synonyms) → retriever/Broker candidate ranking with trust evidence (auditor verification messages) → provider tool calls → aggregation. Every step emits bus messages persisted to the trace store (`messages` table) and streamed via the execution event hub.
- **Ontology governance:** NVIDIA generation → proposal → normalization → mapper → SHACL → auditor → human review → governed KG promotion. No direct KG writes; API returns 503/errors honestly when NVIDIA is unconfigured.
- **Workflows:** graph definitions (`nodes: {id, installation_id, depends_on, retries, require_approval}`) validated server-side (cycles/unknown installations rejected), executed by the durable runner (`app/workflow_durable.py`): checkpointed steps in topological order, pause/resume/replay/recover, per-node approval gates, retries. Execution is **sequential in dependency order** — visualized as such.
- **RAG:** documents are chunked at upload (`DocumentStore`), searched via TF-IDF index + ontology-synonym expansion (`app/knowledge/retrieval.py`, `GET /api/documents/search` with real scores). Grounded generation runs through an installed agent carrying the `document-qa` capability (capability-gated broker selection); collections resolve to documents at run time via installation config.

## 2. External repository reuse register

| Repository | License (verified) | Evaluated for | Decision |
|---|---|---|---|
| PrefectHQ/prefect | Apache-2.0 | Durable execution, retries, recovery | **No code reuse** — engine-scale dependency would duplicate the existing durable runner, which already provides checkpoints/pause/resume/replay/retries. Concepts adopted (already present). |
| langchain-ai/langgraph | MIT | Stateful graphs, checkpointing, human-in-loop | **No code reuse** — would replace ClientAgent/planner/mapper/broker responsibilities (forbidden). Checkpoint/approval concepts already native. |
| crewAIInc/crewAI | MIT | Role-based delegation patterns | **No code reuse** — AgentBazaar's own AgentRegistry is authoritative. |
| retejs/rete (Rete.js) | MIT | Visual DAG editor | **Rejected for integration** — ESM + plugins; import maps are inline scripts blocked by the app CSP (`script-src 'self'`), plus bundle weight. A native vanilla studio editor was built against the existing graph schema instead (same authoring model, zero new dependencies). |
| xyflow/react-flow | MIT | DAG editor | **Rejected** — React library; incompatible with the preserved Jinja2/vanilla architecture. |
| run-llama/llama_index | MIT | Document loaders, hybrid retrieval | **No code reuse** — existing TF-IDF + GraphRAG retrieval (`app/knowledge/retrieval.py`) already covers chunk search with scores and synonym expansion; LlamaIndex would add a parallel index. |
| deepset-ai/haystack | Apache-2.0 | Retrieval pipelines, reranking | **No code reuse** — same reason; pipeline stages are exposed in the RAG workspace over the existing search endpoint. |
| HKUDS/LightRAG | MIT | Graph-based retrieval | **No code reuse** — ontology graph expansion already exists in retrieval; LightRAG's extraction stack would duplicate ingestion. |
| langfuse/langfuse, Arize Phoenix | MIT / Elastic-2.0 | LLM observability | **No external server** — existing trace store (sequenced trace events, messages, metrics) is surfaced in Execution Details (waterfall) and Monitoring (real Prometheus metrics). |
| n8n-io/n8n | Sustainable Use License (restrictive) | Workflow node/credential patterns | **Reference only** — license restricts reuse; node/credential patterns already mirrored by the studio + API-keys flows. |
| activepieces, Flowise, Langflow | MIT/Apache-2.0 (core) | Integration/marketplace patterns | **Reference only** — no code imported; provider/tool marketplace follows the same patterns over the existing registries. |

No third-party code was vendored in this pass. The earlier gateway worker SDKs under `integrations/` remain the only vendored upstream code (MIT, attributed in `integrations/UPSTREAM.md`).

## 3. Endpoint mapping (new/extended this program)

| Area | Endpoints |
|---|---|
| Execution events | `GET /api/executions/events` (SSE, replay via Last-Event-ID) |
| Agents | `PATCH /api/agents/{id}`, `DELETE /api/agents/{id}` (soft archive), `POST /api/agents/{id}/restore`, `GET /api/agents/{id}/readiness`, `GET /api/agents/{id}/runs`, `GET /api/agents/{id}/messages`, `?archived=1` on list/detail |
| Installations | `PATCH /api/installations/{id}` (+`config.document_ids`, `config.collection_ids`) |
| Knowledge | `GET/POST /api/knowledge-collections`, `PATCH/DELETE /api/knowledge-collections/{id}`, `GET /api/documents`, `POST /api/documents` (multipart), `GET /api/documents/{id}/chunks`, `GET /api/documents/search` |
| Page routes (shell) | `/rag`, `/provider-catalog`, `/tool-catalog`, `/collaboration`, `/providers/{tool_id}`, `/agents/{agent_id}`, `/executions/{task_id}`, `/workflow-runs/{run_id}`, `/schedules`, `/api-keys`, `/monitoring` (plus all pre-existing page routes) |

## 4. Page mapping

Dashboard (live collab graph + feed) · Agent Marketplace · My Agents (lifecycle workspace) · Agent Details (6 tabs) · Provider Marketplace (grouped + ranked matching) · Provider Catalog · Tool Catalog · Provider Details · Skills · Documents (lifecycle + collections) · RAG Workspace · Ontology Explorer (focus graph, impact, proposals) · Execution Center (filters) · Execution Details (DAG + communication graph + trace waterfall) · Workflows + Studio · Workflow Runs · Workflow Run Details (DAG + approvals) · Collaboration Center · Trust · Evaluations · Audit Log · Monitoring (+request metrics) · External Registries · Schedules · API Keys · Analytics · Settings · Admin.

## 5. Traceability (requirement → implementation → evidence)

| Requirement | Implementation | Evidence |
|---|---|---|
| Real agent-to-agent communication visible | MessageBus → trace store → ExecutionEventHub SSE → dashboard/collaboration graphs | Browser: live chained task streamed `tool_invoked/feedback/trust_updated`; historical graphs render 10 participants/14 edges |
| Executable DAG (workflows) | Studio editor → `POST /api/workflows/graph` validation → durable runner | Studio-built "Studio Journey" ran to `completed` (444 ms) with step detail |
| Executable DAG (tasks) | Subgoal DAG from `TaskResult.subgoals` on Execution Details | Browser-verified on real tasks |
| RAG with evidence | TF-IDF search scores + ontology matches + grounded generation via document-qa agent | Query "What does the document say about Karachi?" → chunk 0.299, answer cites `pkg_upload_note.txt` |
| Knowledge collections | New table + CRUD + run-time resolution via installation config | `tests/test_knowledge_collections.py` (2/2), UI journey |
| Agent lifecycle | Edit (versioned), publish, install, enable/disable, archive/restore, readiness, test runs | `tests/test_agents_management.py` (7/7) + browser journey |
| Ontology governance | Existing chain + stepper UI + impact analysis | Lifecycle buttons exercised against real proposals store; impact panel live |
| Evaluations / Monitoring / Audit | Real reports, drift/trust/breakers, Prometheus metrics, audit filter | Browser-verified pages; backend suites green |
| URL routing/refresh | Explicit page routes + client router (pushState/popstate/path boot) | 24/24 direct loads + refresh verified |

## 6. Known external blockers (honest)

- **NVIDIA generation** requires configured NVIDIA credentials; without them the API returns errors and the UI surfaces them verbatim (no fallback, by design).
- **Offline planner** decomposes pattern-based intents only; bare document questions need a document-qa agent (the RAG page routes there automatically when one is installed, with a framed retry and an honest note otherwise).
- **LLM generation** is disabled in the demo runtime (`AB_LLM_PROVIDER=none`); answers come from provider fixtures/tools and document extraction.
- **Parallel workflow execution** is not claimed: the durable runner is sequential in dependency order, and every visualization reflects that.
- Visual-regression baselines still depict the pre-shell UI and should be regenerated (`UPDATE_VISUAL=1`) in a dedicated pass.
