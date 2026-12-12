# Product API contract

Reconciliation note: this document distinguishes **implemented** routes (verified against the live FastAPI route table) from **planned** contracts. It was reconciled at I5 against the actual `app.main` routes; no endpoint listed as "planned" should be called as if it exists.

## Cross-cutting rules

- All private routes derive actor and workspace from the session; they do **not** accept caller-supplied ownership. Tenant scoping is enforced server-side (AB-03).
- Mutations require authentication, authorization, and browser CSRF validation.
- New endpoints return JSON resources and consistent structured `detail.code` / `detail.message` errors. Public read endpoints never leak secrets.
- NVIDIA Auto Ontology is the **mandatory sole** ontology engine; there is no generic-LLM fallback. Ontology governance is **read-only** for callers (no KG writes; promotion requires Mapper + SHACL + Auditor + human approval on the backend). See `app/routers/ontology_governance.py` and `app/integration/nvidia_provenance_view.py`.
- Provider credentials are write-only and are never returned; responses expose configured/masked status only. `data/overrides/pricing.yaml` is never modified by clients.
- `pricing.yaml` data, existing behaviour, and read-only provenance remain intact.

## Public read-only surfaces (implemented, I1/I2/I4)

- `GET /api/public/workflows` — public **sample** workflows only. The seeded `agent_weather_guide` is public sample data, not live provider execution.
- `GET /api/public/outcomes` — honest public outcome metrics. Empty/insufficient data is reported truthfully; no fabricated metrics. No private-task data is exposed.
- `GET /api/public/services` — public service listing.
- `GET /api/marketplace/agents` — published public agent versions only.
- **Provider Marketplace** (`/api/tools`, `/api/providers`, `/api/tools/{tool_id}/preview.svg`, `/api/providers/health`, `/api/providers/select`) is distinct from the **Agent Marketplace** (`/api/marketplace/agents`, `/api/agents`, `/agent-marketplace`). The two marketplaces stay separate.
- `GET /api/ontology`, `GET /api/ontology/proposals`, `GET /api/ontology/version`, `GET /api/ontology/impact?subject=`, `GET /ontology-governance`, `GET /api/health`. All `/api/ontology*` routes are **GET-only** and return `read_only: true`.
- **No fake success.** Removed/fake endpoints return `410 Gone` with an explicit retired-contract response. `POST /api/agents/{name}/run` retired `410`. Legacy `/api/scheduled-runs` (`GET`, `POST`, `DELETE /{run_id}`, `POST /{run_id}/run`) all return `410`; use workspace-scoped `/api/schedules`.

## Workspace agent lifecycle

**Implemented** (I1/I2):

- `GET /api/agents` — list own drafts + published in scope; `POST /api/agents` — create draft; `GET /api/agents/{agent_id}` — inspect.
- `POST /api/agents/{agent_id}/publish` — create immutable `agent_versions` row; `POST /api/agents/{agent_id}/install`.
- `GET /api/installations`; `PATCH /api/installations/{installation_id}` (configure/enable); `POST /api/installations/{installation_id}/runs` — execute installed version; run result is a persisted `task_results` record with `trace_events`, readable after refresh.
- **Retired 410 (no fake success):** `POST /api/agents/{name}/run` always raises `410` — its in-memory canned `status: success` payloads were removed; use `POST /api/installations/{installation_id}/runs`. Real execution is the bounded, access-checked installation path.
- Discovery promotion (I1): `POST /api/discovery/sync`, `POST /api/discovery/add`, `GET /api/discovery/candidates`; verified discovery providers are promoted into `ProviderRegistry`, not faked.

**Planned (not yet implemented; do not call as existing):**

- `PATCH|DELETE /api/agents/{agent_id}` (edit/archive own draft), `POST /api/agents/{agent_id}/validate`, `POST /api/agents/{agent_id}/test-runs`, `GET /api/marketplace/agents/{agent_id}`, `POST /api/marketplace/agents/{agent_id}/install`, `PATCH|DELETE /api/installations/{id}`. Install path is `POST /api/agents/{agent_id}/install`, not `/api/marketplace/agents/{agent_id}/install`.

## Workflow, run, and analytics surfaces

**Implemented:**

- `POST /api/workflows`, `GET /api/workflows`, `DELETE /api/workflows/{workflow_id}`, `POST /api/workflows/{id}/validate`, `POST /api/workflows/{id}/runs`, `GET /api/workflows/{id}/runs`, `GET /api/workflow-runs/{workflow_run_id}`, `GET /api/workflows/graph`, `POST /api/workflows/graph`.
- `GET /api/tasks/{task_id}`, `GET /api/tasks/{task_id}/messages`, `GET /api/tasks/recent`, `POST /api/tasks`, `GET /api/tasks/{task_id}/export`, `POST /api/tasks/{task_id}/feedback`, `POST /api/tasks/{task_id}/share`, saved tasks, owner-scoped. Execution Center page: `GET /runs`. POST `/api/tasks` remains the existing planner/orchestrator entry point; knowledge source IDs must be explicitly selected and accessible; task feedback/export/share remain owner scoped.
- `GET /api/analytics`, `GET /api/admin/analytics`, `GET /api/metrics`, `GET /api/monitoring`. No `/api/analytics/summary` route.
- `GET /api/workflow-runs/{id}` is the run-resource read; there is **no** `/api/runs` collection, `POST /api/runs/{id}/cancel`, or `/retry` route. (Planned run surface `GET /api/runs`, cancel/retry, `run_steps`/`run_events` names do not match current schema; current children are `task_results` + `trace_events` + `workflow_runs`.)

## Integrations (API keys; `/api/integrations` not implemented)

- Provider credentials: `GET|POST /api/api-keys`, `DELETE /api/api-keys/{provider}`, `GET /api/auth/api-keys`, `POST /api/auth/api-keys`, `GET /api/api-keys`. Secrets are write-only/masked. No `/api/integrations` resource exists. Discovery uses `POST /api/discovery/sync`, `POST /api/discovery/add`, `GET /api/discovery/candidates`. MCP via `/mcp`, `/api/mcp/*`.

## Compatibility APIs

- `POST /api/tasks` (planner/orchestrator), task detail/messages, feedback, export, sharing, `GET /api/tasks/recent`, `GET /api/tasks/saved`, `POST /api/saved-tasks`, `GET|POST /api/schedules`, `POST /api/schedules/run-due`, `DELETE /api/schedules/{schedule_id}`. Legacy `/api/scheduled-runs` retired (410); see above.

## Run resource minimum (implemented `workflow_runs`)

```json
{"workflow_run_id":"wfr_...","workflow_id":"wf_...","version_id":"wfv_...","actor_user_id":"...","workspace_id":"...","status":"queued|running|completed|failed|cancelled","input_text":"...","result_json":{},"created_at":"UTC ISO-8601","finished_at":null}
```
Task results expose `{"task_id","task","status","result_json","created_at","owner_user_id","owner_workspace_id"}`; trace events are append-only `trace_events`. Secret values are redacted; no private data is exposed to unauthorized users.

## Completion evidence

A surface is "complete" only with verified runtime behaviour, no fake success, no fabricated metrics, authorization preserved, read-only ontology preserved, and the full test suite + bundle budgets + `node --check` green. See `docs/requirements-traceability.md` "Completion-evidence criteria".
