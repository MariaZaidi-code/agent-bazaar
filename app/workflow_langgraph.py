"""LangGraph execution engine for synchronous workflow runs (integration B).

Compiles the SAME graph JSON that the Workflow Studio serializes (nodes with
``id`` / ``type`` / ``depends_on`` / ``config`` / ``position``) into a
``langgraph.graph.StateGraph`` and executes it through the shared typed
executor ``app.workflow_nodes.execute_node`` — one executor, so node
semantics (validation, bounded retries, condition gating, skip propagation,
per-node input/output/error capture) are identical across engines.

What LangGraph concretely adds over the sequential loop:

* independent branches execute **concurrently** inside one superstep;
* a failed node stops only the nodes **downstream of it** through
  **conditional edges** — independent branches keep executing, and every
  node that never runs is recorded as ``blocked`` naming its real blocker;
* ``astream(stream_mode="updates")`` yields per-superstep updates that are
  published to the existing ``ExecutionEventHub`` (SSE
  ``GET /api/executions/events``), giving streaming execution updates.

Adapters — no new registries, databases or execution records:

* state channels: ``Annotated[dict, operator.or_]`` merges node outputs,
  ``Annotated[list, operator.add]`` accumulates step records;
* persistence stays in ``platform.finish_workflow_run`` (same
  ``workflow_runs`` table, same result payload shape as before);
* graph node names are internal (``n0``, ``n1``, …) so any valid workflow
  node id round-trips untouched as the outputs key the frontend inspects.
"""

from __future__ import annotations

import operator
import time
from datetime import UTC, datetime
from typing import Annotated, Any, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Command

from app.workflow_nodes import execute_node

__all__ = ["WorkflowState", "run_workflow_graph"]


class WorkflowState(TypedDict):
    """LangGraph channels for a workflow run (reducers, not plain fields)."""

    task: str
    outputs: Annotated[dict[str, Any], operator.or_]
    steps: Annotated[list[dict[str, Any]], operator.add]
    failed_nodes: Annotated[list[str], operator.add]


def _step_output(step: dict[str, Any]) -> dict[str, Any]:
    """The outputs contract shared with the sequential loop."""
    return step.get("output") or {
        "answer": step.get("answer", ""),
        "task_id": step.get("task_id", ""),
    }


async def run_workflow_graph(
    state: Any,
    *,
    ordered: list[dict[str, Any]],
    task: str,
    outputs: dict[str, Any],
    workspace_id: str,
    user_id: str,
    events: Any | None = None,
    run_id: str = "",
) -> tuple[list[dict[str, Any]], dict[str, Any], str]:
    """Execute a validated DAG with LangGraph and return (steps, outputs, status).

    ``ordered`` is the topologically sorted node list produced by
    ``validate_workflow_graph`` — the same list the sequential loop uses.
    The status contract matches the sequential engine exactly: ``failed`` when
    nothing completed, ``partial`` when some nodes completed before a failure,
    otherwise ``completed``.  Never raises for node failures (``execute_node``
    swallows them into step records); only programming errors propagate.
    """
    if not ordered:
        return [], dict(outputs), "completed"

    nodes: dict[str, dict[str, Any]] = {str(node["id"]): node for node in ordered}
    order_index: dict[str, int] = {nid: i for i, nid in enumerate(nodes)}

    # Graph-internal names are always identifier-safe; the real node id stays
    # the key in state["outputs"] and in the step records the UI inspects.
    graph_name: dict[str, str] = {nid: f"n{i}" for i, nid in enumerate(nodes)}
    real_id: dict[str, str] = {name: nid for nid, name in graph_name.items()}

    builder = StateGraph(WorkflowState)

    def _make_node(node: dict[str, Any]):
        node_id = str(node["id"])

        async def _run(current: WorkflowState) -> dict[str, Any]:
            deps = [str(dep) for dep in (node.get("depends_on") or []) if str(dep) in nodes]
            # Gate on THIS node's own dependencies only — a sibling failure
            # must never stop an independent branch whose dependencies all
            # completed (the docstring contract above).
            failed_set = set(current.get("failed_nodes") or [])
            blocked_set = {
                str(item.get("step_id"))
                for item in current.get("steps") or []
                if item.get("status") in ("failed", "blocked")
            }
            unmet = [dep for dep in deps if dep in failed_set or dep in blocked_set]
            if unmet:
                # A direct dependency failed or was blocked: record this node
                # as blocked (naming the real blocker) and end this branch.
                node_type = str(node.get("type") or "agent")
                now_iso = datetime.now(UTC).isoformat()
                retries = int(node.get("retries") or 0)
                blocked_step: dict[str, Any] = {
                    "step_id": node_id,
                    "type": node_type,
                    "agent": str(node.get("name") or node.get("label") or node_id),
                    "task_id": "",
                    "status": "blocked",
                    "answer": "",
                    "error": "Blocked: upstream step(s) " + ", ".join(unmet) + " did not complete.",
                    "input": {"depends_on": deps},
                    "output": {"node_type": node_type, "error": "blocked"},
                    "started_at": now_iso,
                    "finished_at": now_iso,
                    "duration_ms": 0,
                    "attempts": 0,
                    "max_attempts": 1 + retries,
                    "retries": 0,
                }
                return Command(goto=END, update={"steps": [blocked_step]})
            if events is not None:
                events.publish(
                    workspace_id,
                    "workflow_step",
                    kind="WorkflowStep",
                    run_id=run_id,
                    node_id=node_id,
                    node_type=str(node.get("type") or ""),
                    label=str(node.get("name") or node.get("label") or ""),
                    status="running",
                )
            step = await execute_node(
                state,
                node,
                current["task"],
                current["outputs"],
                workspace_id=workspace_id,
                user_id=user_id,
            )
            if step.get("status") == "failed":
                # A failed step produced no usable value. Returning a Command
                # supersedes this node's static edge and routes straight to
                # END, so no downstream join ever sees all of its parents.
                return Command(
                    goto=END,
                    update={"steps": [step], "failed_nodes": [node_id]},
                )
            return {"steps": [step], "outputs": {node_id: _step_output(step)}}

        return _run

    for nid, node in nodes.items():
        builder.add_node(graph_name[nid], _make_node(node))

    # Static edges, with multi-parent dependencies expressed as a joining edge
    # (``add_edge([a, b], child)``) so the child runs exactly once after every
    # parent has completed. Routing each parent to the child separately made
    # merge/output nodes execute once per parent.
    for nid, node in nodes.items():
        deps = [str(dep) for dep in (node.get("depends_on") or []) if str(dep) in nodes]
        if not deps:
            builder.add_edge(START, graph_name[nid])
        elif len(deps) == 1:
            builder.add_edge(graph_name[deps[0]], graph_name[nid])
        else:
            builder.add_edge([graph_name[dep] for dep in deps], graph_name[nid])

    compiled = builder.compile()

    initial: WorkflowState = {
        "task": task,
        "outputs": dict(outputs),
        "steps": [],
        "failed_nodes": [],
    }

    final_steps: list[dict[str, Any]] = []
    final_outputs: dict[str, Any] = dict(outputs)
    failed: list[str] = []

    async for update in compiled.astream(initial, stream_mode="updates"):
        for name, node_update in update.items():
            if not isinstance(node_update, dict):
                continue
            node_updates_outputs = node_update.get("outputs")
            if isinstance(node_updates_outputs, dict):
                final_outputs.update(node_updates_outputs)
            failed.extend(str(item) for item in (node_update.get("failed_nodes") or []))
            for step in node_update.get("steps") or []:
                final_steps.append(step)
                if events is not None:
                    events.publish(
                        workspace_id,
                        "workflow_step",
                        kind="WorkflowStep",
                        run_id=run_id,
                        node_id=str(step.get("step_id") or real_id.get(name, name)),
                        node_type=str(step.get("type") or ""),
                        label=str(step.get("agent") or ""),
                        status=str(step.get("status") or ""),
                        duration_ms=step.get("duration_ms"),
                    )

    # Persist steps in topological order regardless of completion order so
    # concurrent branches produce a stable, inspectable history.
    final_steps.sort(key=lambda item: order_index.get(str(item.get("step_id")), 1 << 30))

    if failed:
        # Downstream nodes that never ran must be recorded as blocked with
        # the failed/blocking dependencies named — never silently absent.
        executed_ids = {str(item.get("step_id")) for item in final_steps}
        blocked_ids: set[str] = set(failed) | {
            str(item.get("step_id")) for item in final_steps if item.get("status") == "blocked"
        }
        now_iso = datetime.now(UTC).isoformat()
        blocked_records: list[dict[str, Any]] = []
        for node in ordered:
            nid = str(node["id"])
            if nid in executed_ids:
                continue
            deps = [str(dep) for dep in (node.get("depends_on") or []) if str(dep) in nodes]
            blockers = [dep for dep in deps if dep in blocked_ids]
            if not blockers and deps:
                blockers = deps
            blocked_ids.add(nid)
            retries = int(node.get("retries") or 0)
            blocked_records.append(
                {
                    "step_id": nid,
                    "type": str(node.get("type") or "agent"),
                    "agent": str(node.get("name") or node.get("label") or nid),
                    "task_id": "",
                    "status": "blocked",
                    "answer": "",
                    "error": (
                        "Blocked: upstream step(s) "
                        + ", ".join(blockers or ["(failed)"])
                        + " did not complete."
                    ),
                    "input": {"depends_on": deps},
                    "output": {"node_type": str(node.get("type") or "agent"), "error": "blocked"},
                    "started_at": now_iso,
                    "finished_at": now_iso,
                    "duration_ms": 0,
                    "attempts": 0,
                    "max_attempts": 1 + retries,
                    "retries": 0,
                }
            )
        final_steps.extend(blocked_records)
        final_steps.sort(key=lambda item: order_index.get(str(item.get("step_id")), 1 << 30))

    if failed:
        completed = [item for item in final_steps if item.get("status") == "completed"]
        status = "failed" if not completed else "partial"
    else:
        status = "completed"
    return final_steps, final_outputs, status
