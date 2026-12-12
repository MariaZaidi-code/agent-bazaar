# Agent Bazaar implementation roadmap

This roadmap defines the phases and evidence required to consider each complete. Current progress is recorded in `CURRENT_STATE_AUDIT.md`.

| Phase | Outcome | Completion evidence | State |
|---|---|---|---|
| 0. Audit and secure | Inventory current system; fix tenant leaks, public migration, admin boundaries, CSRF | Isolation/restart tests and audit updated | In progress |
| 1. Product contracts | Product requirements, architecture, data model, API contracts, navigation/design contract | Docs agree on entities, ownership, statuses, API behavior | In progress |
| 2. Persistent domain | Versioned migrations and repositories for agents, versions, installs, integrations, workflows, runs | Migration/reopen/scope tests | Not started |
| 3. Agent lifecycle | Create, validate, test, publish, browse, install, configure, pause/remove; real records | End-to-end API journey with persisted state | Not started |
| 4. Bounded execution | Run installed agent with declared tools, inputs, selected knowledge, persisted trace/output | Allowlist and ownership tests; real result visible after refresh | Not started |
| 5. Workflow engine | Versioned DAG validation and step execution with dependency/error states | Multi-step workflow API and persisted run inspection | Not started |
| 6. Integrations | Discover/import API definitions, map/verify, connect workspace credentials safely | Add/test/disable lifecycle; no secret in responses/logs | Not started |
| 7. Knowledge | Workspace libraries, explicit run attachment, retrieval citations and deletion semantics | Cross-tenant tests and cited result | Partially implemented |
| 8. Execution center | Searchable runs, live/recent trace, detail, failure explanation, retries/cancel where safe | Server-derived run list/detail and transitions | Not started |
| 9. Analytics | Persisted usage, success/failure, latency, agent/workflow breakdown | Metrics match run fixtures and scope | Partially implemented |
| 10. Unified UI and release hardening | Consistent navigation, usable states, responsive UI, accessible forms, operations docs | Journey checks, full test suite, smoke run | In progress |

## Delivery order

Complete security invariants first, then make one end-to-end vertical slice (definition -> version -> install -> run -> inspect) before broadening to workflow and integration surfaces. Each phase must preserve existing useful orchestration and include migration, API, UI, and evidence work for its scope. Avoid UI-only feature completion.
