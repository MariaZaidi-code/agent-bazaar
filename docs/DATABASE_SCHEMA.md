# Product data model — current schema + migration contract

Target contract reconciled with actual SQLite schema at I5. Naming note (Gate-0): this document previously diverged from code (`runs` vs `workflow_runs`, `workflows` vs `workflow_definitions`); names below match the implemented tables. Migration/target additions are explicitly marked **(target)**.

## Tenancy and ownership

- Tenant-owned entities carry `workspace_id`; person-created/configured records also carry `created_by`/`owner_user_id`. Foreign keys and service checks prevent cross-workspace references.
- `workspaces(workspace_id, name, ...)`; `memberships(user_id, workspace_id, role, PRIMARY KEY(user_id, workspace_id))`. Role-based access (AB-03); viewer cannot gain admin; admin operations enforced server-side.
- Users: `users(user_id, email UNIQUE, display_name, password_hash, is_admin, created_at)` (platform auth); a separate `users` table exists in `app/auth.py`. Passwords are hashed (`password_hash` + `salt`); never stored plaintext. Secrets are not committed; `data/overrides/pricing.yaml` unchanged.

## Implemented platform tables (SQLite; `schema_migrations(version, applied_at)`)

**Agents**
- `agents(agent_id PK, owner_user_id NOT NULL, workspace_id NOT NULL, name, summary, category DEFAULT 'custom', visibility DEFAULT 'private', created_at, updated_at)`. `visibility` includes `private|workspace|public`; public catalogue listing only after publication.
- `agent_versions(version_id PK, agent_id FK→agents ON DELETE CASCADE, version INTEGER, instructions, capabilities_json DEFAULT '[]', input_schema_json DEFAULT '{}', output_schema_json DEFAULT '{}', permissions_json DEFAULT '{}', status DEFAULT 'draft', created_at, UNIQUE(agent_id, version))`. Immutable once published. (Actual column `capabilities_json`, not `release_notes`; `release_notes` **(target)**.)
- `agent_installations(installation_id PK, agent_id FK→agents ON DELETE CASCADE, version_id FK→agent_versions, workspace_id NOT NULL, installed_by NOT NULL, config_json DEFAULT '{}', enabled DEFAULT 1, created_at, UNIQUE(workspace_id, agent_id))`. No secrets in config.

**External agents**
- `external_agents(endpoint_url PK, owner_user_id NOT NULL, workspace_id NOT NULL, name, summary, provider, version, protocol_version, skills_json DEFAULT '[]', capabilities_json DEFAULT '[]', verification DEFAULT 'unverified', verification_json DEFAULT '{}', card_json DEFAULT '{}', created_at, updated_at, verified_at, rpc_url DEFAULT ''`. `endpoint_url` is the identity; `verification` is `unverified|rejected|partial|verified`; workspace-scoped. No secrets.

**Skills marketplace**
- `skills(skill_id PK, owner_user_id NOT NULL, workspace_id NOT NULL, name NOT NULL, slug NOT NULL, summary, category DEFAULT 'custom', tags_json DEFAULT '[]', visibility DEFAULT 'private', version DEFAULT '1.0.0', instructions, capabilities_json DEFAULT '[]', created_at, updated_at, UNIQUE(workspace_id, slug))`. `visibility` includes `private|workspace|public`.
- `skill_versions(version_id PK, skill_id FK→skills ON DELETE CASCADE, version, instructions, capabilities_json DEFAULT '[]', summary, readme, changelog, status DEFAULT 'published', created_at, UNIQUE(skill_id, version))`. Semantic versions; append-only.
- `skill_installations(installation_id PK, skill_id FK→skills ON DELETE CASCADE, version, workspace_id NOT NULL, installed_by NOT NULL, enabled DEFAULT 1, created_at, UNIQUE(workspace_id, skill_id))`. `version` pins an existing `skill_versions.version`.

**Workflows**
- `workflows(...)` and `workflow_definitions(workflow_id PK, owner_user_id NOT NULL, workspace_id NOT NULL, name NOT NULL, created_at, updated_at)`. Both names exist; the canonical workflow store used by runs is `workflow_definitions`. `workflow_versions(version_id PK, workflow_id FK→workflow_definitions, version, graph_json, created_at)`. Gate-0 noted `workflows` vs `workflow_definitions` naming; both are present.
- `workflow_runs(workflow_run_id PK, workflow_id FK→workflow_definitions, version_id FK→workflow_versions, actor_user_id NOT NULL, workspace_id NOT NULL, status, input_text NOT NULL, result_json DEFAULT '{}', created_at, finished_at, checkpoint_json DEFAULT '{}', pause_requested DEFAULT 0)`. **Not `runs`.** Terminal states immutable. `status` includes queued/running/completed/failed/cancelled/needs_input + durable `paused`, `awaiting_approval`, `rejected`. Durable runs checkpoint `next_index`, `outputs`, `steps`, `approvals`, `approval_log`, `ordered`, `task`, `pending_node_id`, `awaiting_approval`; per-step `retries`, `attempts`, `duration_ms`, `started_at`, `finished_at`.

**Runs, trace, documents, misc**
- `task_results(task_id PK, task NOT NULL, status, result_json, created_at, owner_user_id DEFAULT 'user_demo', owner_workspace_id DEFAULT 'ws_demo')`. Not `runs`. 
- `trace_events(id PK AUTOINCREMENT, task_id NOT NULL, seq, timestamp, event_type, actor, summary, data_json)`. Append-only; secrets redacted; scope via parent. Not `run_events`. No `run_steps` table. **(target)** `run_steps`, `run_knowledge`, `run_integrations`, `run_events`.
- `messages`, `task_feedback`, `scheduled_runs`, `saved_tasks`, `shares`, `favorites`, `notifications`, `webhooks`, `api_keys`, `sessions`, `settings`, `user_settings`, `feature_flags`, `provider_overrides`, `audit_log`, `cache`, `platform_meta`, `trust_state`, `trust_history`, `trust_capability`, `documents`, `document_chunks`.
- `scheduled_runs` table exists (`app/core/scheduled_runs.py`) + `/api/admin/export|import`, but public `/api/scheduled-runs*` routes return `410`; workspace-scoped scheduling is `/api/schedules`. 
- **No `integrations` table.** Provider connectors/credentials are `api_keys` (encrypted `ciphertext`/`encrypted_value`, never returned); `api_keys` shape differs between modules. `integrations` is **(target)**. 
- Demo SQL provider tables `students`, `faculty`, `courses`, `enrollments` (`app` SQL provider dataset) are sample data, not platform tenant tables.

## Entity summary (target + current)

| Entity | Current table(s) | Key fields | Lifecycle / constraints |
|---|---|---|---|
| agents | `agents` | `agent_id`, `owner_user_id`, `workspace_id`, `name`, `summary`, `category`, `visibility`, timestamps | Draft identity; public listing only after publication |
| agent_versions | `agent_versions` | `version_id`, `agent_id`, `version`, `instructions`, `*_schema_json`, `capabilities_json`, `permissions_json`, `status`, `created_at` | Immutable once published; `UNIQUE(agent_id, version)` |
| agent_installations | `agent_installations` | `installation_id`, `workspace_id`, `agent_id`, `version_id`, `config_json`, `enabled`, `installed_by`, `created_at` | `UNIQUE(workspace_id, agent_id)`; no secrets in config |
| workflows | `workflows`, `workflow_definitions` | `workflow_id`, `owner_user_id`, `workspace_id`, `name`, timestamps | Stable identity |
| workflow_versions | `workflow_versions` | `version_id`, `workflow_id`, `version`, `graph_json`, `created_at` | Immutable graph; validated DAG; same-workspace installs |
| runs / workflow_runs | `workflow_runs`, `task_results` | `workflow_run_id`/`task_id`, `workspace_id`, `actor_user_id`/`owner_*`, `status`, `input`, `result_json`, `created_at`, `finished_at` | Exact version reference; scoped reads; terminal states immutable |
| trace_events | `trace_events` | `id`, `task_id`, `seq`, `event_type`, `actor`, `summary`, `data_json`, `timestamp` | Append-only; redact secrets; scope via parent |
| integrations | `api_keys` | `user_id`, `provider`, `ciphertext`, `updated_at` | Secret stored encrypted; masked API view; **no `integrations` table** **(target)** |

## Migration approach

Additive, idempotent SQL migrations; `schema_migrations(version, applied_at)`. Add indexes for `(workspace_id, created_at)`, status/date run queries, agent/version lookup. Create child rows and owner fields before exposing write routes. Migrate legacy run ownership only where audit evidence exists; quarantine ambiguous rows instead of assigning them to a shared demo user. Backups and rollback before production schema upgrades. No destructive migration in I1–I5; `pricing.yaml` byte-identical to HEAD.
