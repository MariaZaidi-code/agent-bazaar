# Agent Bazaar product architecture

## Runtime shape

```text
Browser UI
  -> FastAPI gateway (identity, workspace context, validation, permissions, rate limits)
  -> Application services (catalogue, agent studio, installations, integrations, workflows, runs)
  -> Agent runtime (bounded existing planner/orchestrator + declared tool allowlist)
  -> Provider/integration adapters
  -> SQLite domain stores today; storage interfaces permit PostgreSQL/object-store migration
```

The existing planner, ontology, knowledge graph, retrieval, provider registry, trust ranking, circuit breakers, auditor, and trace store remain useful orchestration primitives. They are not themselves the product's agent marketplace. Product records must wrap these primitives with persisted definitions, versions, installations, permissions, and runs.

## Ownership boundaries

- **Gateway:** derives user/workspace from the authenticated session. Request bodies cannot choose their own owner.
- **Platform store:** identities, workspaces, memberships, settings, audit records, schedules, and current product-domain records.
- **Document store:** document bytes/metadata/chunks; every retrieval receives a validated list of accessible document IDs.
- **Trace store:** run result/trace; each run is assigned owner scope and every read/export/share check applies it.
- **Runtime:** receives a versioned agent configuration and capability allowlist; never selects undeclared tools.
- **Integration service:** resolves connector metadata separately from credentials; credentials are encrypted/referenced and masked in API/UI.
- **Workflow service:** validates a DAG, persists immutable workflow versions, creates one parent run and step records, and records dependency outcomes.

## Execution lifecycle

`queued -> running -> completed | failed | cancelled | needs_input`

The initial synchronous runner may execute inline, but the persisted lifecycle and service interface must permit a worker queue later. Persist `running` before execution, append trace events as work happens, then finalize exactly one terminal status. A client disconnect must not imply cancellation.

## Security boundaries

- Scope checks occur in service methods as well as routes for owner-controlled resources.
- Catalogue publication is distinct from installation; public definition/version data contains no workspace secrets.
- Tool selection is constrained by the published version's capability IDs, then further restricted by installation settings and workspace integration availability.
- Knowledge is explicit per run; never implicitly search all documents belonging to a workspace.
- External calls carry request/run IDs, bounded timeouts, and redacted logs.

## Persistence strategy

Do not perform an unreviewed database rewrite. Current deployment uses multiple SQLite stores. Add an explicit schema version and idempotent migrations to the platform store for new product entities, keep existing stores behind service/repository interfaces, and record the migration path to PostgreSQL when multi-process writes, tenant volume, or queue concurrency require it. File/object storage remains behind a document storage interface.

## System contracts

- IDs are opaque strings, timestamps are UTC ISO-8601, all list endpoints are workspace scoped, and mutations return the updated resource.
- API errors use `{ "detail": { "code": "...", "message": "..." } }` for new endpoints.
- Published agent versions and workflow versions are immutable. Editing creates a draft/new version.
- A run stores exact agent/workflow version IDs and integration identifiers used (never credential values).
- Existing task orchestration remains available as a platform-level task route while agent runs become the product path.
