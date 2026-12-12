# Agent Bazaar product requirements

## Product promise

Agent Bazaar is a workspace where people find task-focused agents, add them to their workspace, connect approved tools and knowledge, run them, and inspect what happened. A user should be able to answer: what can this agent do, what will it access, what did it do, and what did it produce?

## People and primary jobs

- **Workspace member:** find and run a trusted agent without understanding the implementation.
- **Agent builder:** define an agent's purpose, instructions, capabilities, inputs, outputs, and access limits; test it; publish a version.
- **Workspace admin:** manage members, integrations, policies, and shared installations.
- **Public visitor:** browse public agent listings and understand setup and permission requirements before joining.

## Product objects

- **Agent definition:** authored identity and behavior, with an immutable published version.
- **Agent version:** instructions, input/output contract, capability allowlist, risk declaration, and release notes.
- **Installation:** workspace's configured copy of a version, with enabled/paused state and workspace-specific settings.
- **Integration:** a workspace-scoped connector and credential reference. Secret values never appear in normal API responses.
- **Workflow:** a versioned directed graph of installed agent steps, dependencies, conditions, and input mappings.
- **Run:** durable execution record with actor, workspace, version references, status, timestamps, output, errors, and trace events.
- **Knowledge source:** workspace-owned data with explicit visibility and explicit selection for each run.

## Required user journeys

1. Browse and search agents; inspect purpose, example, permissions, integrations, and version.
2. Install a version to a workspace; configure only the required inputs; pause or remove it.
3. Create an agent from a clear purpose and bounded capabilities; validate and test before publishing.
4. Run an installed agent with an input form and optional explicitly selected knowledge sources.
5. Build a workflow from installed agents; validate dependencies and input mappings before execution.
6. Inspect run status, per-step events, output, failures, and retry/cancel controls where supported.
7. Connect, test, rotate, disable, and remove workspace integrations.
8. Review usage, success rates, failures, and latency from persisted run records.

## Quality and safety requirements

- Every private record is scoped to both user and workspace; public catalogue records are read-only to visitors.
- Writes require authentication and CSRF protection in browser sessions. Admin operations require workspace-admin authorization.
- An agent can only invoke declared capabilities and only access explicitly supplied knowledge IDs and workspace integrations.
- Run and workflow transitions are persisted; refresh/restart must not erase completed work or turn an unknown run into a success.
- The UI explains unfamiliar terms in plain language and shows permission and data-access requirements before install/run.
- Empty, loading, success, partial-success, failure, and permission-denied states are designed for every primary journey.
- Analytics are computed from persisted records and clearly distinguish unavailable metrics from zero.

## Out of scope for the first production release

Untrusted arbitrary code execution, marketplace payments, public secret sharing, guaranteed exactly-once external side effects, and unrestricted autonomous agents. These need separate isolation, billing, and abuse controls.
