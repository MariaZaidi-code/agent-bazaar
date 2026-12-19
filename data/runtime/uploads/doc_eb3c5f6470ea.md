# Workflow Studio Guide

Workflow Studio is AgentBazaar's DAG execution environment. A workflow is a
saved graph of typed nodes; running it executes every node for real through the
platform's existing execution engine and records an execution trace.

## Node types

- **input** — the entry point of the graph. Its value is available to
  downstream nodes as `$input`.
- **agent** — runs an installed agent. The node carries the `installation_id`
  of the agent installation and a `task` template. Templates can reference
  upstream results, for example `$retrieve.answer` or `$classify.answer`.
  Optional `document_ids` ground the agent run in workspace knowledge.
- **tool** — invokes a registered catalogue tool directly with `tool_id` and
  `params`. Parameters may reference `$input`. The tool executes against its
  real provider; failures are recorded on the step.
- **knowledge** — runs TF-IDF retrieval over the workspace document index
  with `query` and `top_k`; the retrieved passages become `$node.answer`.
- **auditor** — evidence gate. With `require_nonempty: true` the step fails if
  upstream answers are empty, so a workflow cannot silently succeed with no
  evidence.
- **merge** — combines the answers of several upstream branches into one.
- **output** — declares the final result of the workflow.

## Dependencies and execution

`depends_on` lists the node ids a node waits for. Independent branches run in
parallel; dependent nodes wait for their inputs. Nodes may declare `retries`
and `require_approval`. Node positions are editor layout only.

## Validating a graph

Use the **Validate** button in the studio, or call:

    POST /api/workflows/{workflow_id}/validate

The response contains an `errors` list. An empty list means the graph is
structurally valid: every dependency resolves, every installation exists and
every node type is supported.

## Running a workflow

    POST /api/workflows/{workflow_id}/runs
    {"input": "..."}

The response contains the run record: `workflow_run_id`, `status`,
`total_duration_ms` and a `steps` array. Each step carries `step_id`, `type`,
`status`, `duration_ms`, the `task_id` of the underlying execution (when the
node is an agent or tool), its `answer` and any `error`.

## Execution history

Every run — including intermediate step outputs, durations and errors — is
persisted and visible on the **Workflow runs** page. Reopening a saved graph
restores the exact nodes, dependencies and configurations that were validated,
so a workflow is a reusable execution resource, not a picture.
