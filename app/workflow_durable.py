"""Durable workflow execution: checkpointed runs, pause/resume, replay,
recovery, and human approval checkpoints.

Built *on* AgentBazaar's existing DAG workflow engine — this module does not
create a second engine.  Validation, topological ordering, per-node retry,
step outputs, step timing, workflow versioning, run persistence, audit and
authorization are reused.  What is added is durability:

* Every completed step is checkpointed to SQLite before the next step runs;
  outputs and per-step records survive pauses, rejections, failures and
  process restarts.
* ``pause`` stops at the next step boundary; ``resume`` restores checkpoint
  and continues.
* ``recover`` restarts a failed/paused run from the first incomplete step,
  reusing outputs from steps already completed.
* ``replay`` re-executes a recorded run from scratch as a *new* run on the
  same workflow version + input; the original run is untouched.
* A node flagged ``require_approval`` pauses *before* executing; an
  authorized reviewer ``approve``s to continue or ``reject``s to stop.  A
  rejection is recorded, never converted into a silent skip or a fake
  success.  Approval/rejection history is kept in the checkpoint.

Patterns reviewed against openly-licensed workflow references; implemented
independently for AgentBazaar (no external engine; no KG writes).
"""

from __future__ import annotations

import json
import time
from datetime import UTC, datetime
from typing import Any

# Holds references to spawned asyncio tasks so they are not garbage-collected.
DURABLE_TASKS: set[Any] = set()


def _iso() -> str:
    return datetime.now(UTC).isoformat()


def _spawn(coro: Any) -> None:
    import asyncio

    task = asyncio.create_task(coro)
    DURABLE_TASKS.add(task)
    task.add_done_callback(DURABLE_TASKS.discard)


def _pause_requested(platform: Any, run_id: str, workspace_id: str) -> bool:
    return bool(platform.workflow_run_checkpoint(run_id, workspace_id).get("pause_requested"))


def _result_payload(steps: list[dict[str, Any]], outputs: dict[str, Any]) -> dict[str, Any]:
    return {
        "steps": steps,
        "outputs": outputs,
        "total_duration_ms": int(sum(int(step.get("duration_ms") or 0) for step in steps)),
    }


def _checkpoint(
    *,
    next_index: int,
    outputs: dict[str, Any],
    steps: list[dict[str, Any]],
    approvals: list[str],
    approval_log: list[dict[str, Any]],
    ordered: list[dict[str, Any]],
    task: str,
    pending_node_id: str = "",
    awaiting_approval: bool = False,
) -> dict[str, Any]:
    return {
        "next_index": next_index,
        "outputs": outputs,
        "steps": steps,
        "approvals": approvals,
        "approval_log": approval_log,
        "ordered": ordered,
        "task": task,
        "pending_node_id": pending_node_id,
        "awaiting_approval": awaiting_approval,
    }


async def _execute_step(
    state: Any, node: dict[str, Any], task: str, outputs: dict[str, Any], workspace_id: str, user_id: str
) -> dict[str, Any]:
    """Run one node (with its bounded retry policy) → step record.  No state mutation here."""
    installed = state.platform.installation(node["installation_id"], workspace_id)
    if installed is None:  # was validated earlier; report honestly rather than crash
        return {
            "step_id": node["id"],
            "agent": node["id"],
            "status": "failed",
            "error": "Installed agent no longer available.",
            "attempts": 0,
            "duration_ms": 0,
            "started_at": _iso(),
            "finished_at": _iso(),
        }
    dependencies = {dep: outputs.get(dep, {}) for dep in node.get("depends_on", [])}
    prompt = (
        f"Agent purpose: {installed['summary']}\n\nInstructions: {installed['instructions']}"
        f"\n\nWorkflow input: {task}\n\nOutputs from earlier steps: "
        f"{json.dumps(dependencies, default=str)[:8000]}"
    )
    retries = max(0, min(3, int(node.get("retries", 0) or 0)))
    max_attempts = 1 + retries
    attempts = 0
    started_at = _iso()
    t0 = time.perf_counter()
    result = None
    while attempts < max_attempts:
        attempts += 1
        result = await state.client.run(prompt, allowed_tool_ids=installed["capabilities"])
        if result.status.value == "completed":
            break
    finished_at = _iso()
    duration_ms = int((time.perf_counter() - t0) * 1000)
    status = result.status.value if result is not None else "failed"
    error = result.error if result is not None else "Step did not run."
    answer = result.answer if result is not None else ""
    task_id = result.task_id if result is not None else ""
    if result is not None:
        state.traces.set_owner(result.task_id, user_id, workspace_id)
    step = {
        "step_id": node["id"],
        "agent": installed["name"],
        "task_id": task_id,
        "status": status,
        "answer": answer,
        "error": error,
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_ms": duration_ms,
        "attempts": attempts,
        "max_attempts": max_attempts,
        "retries": retries,
    }
    return step


async def run_durable_workflow(
    state: Any,
    workflow_run_id: str,
    ordered: list[dict[str, Any]],
    task: str,
    *,
    user_id: str,
    workspace_id: str,
    start_index: int = 0,
    outputs: dict[str, Any] | None = None,
    steps: list[dict[str, Any]] | None = None,
    approvals: list[str] | None = None,
    approval_log: list[dict[str, Any]] | None = None,
) -> None:
    """Execute a checkpointed workflow run to completion / pause / await /
    failure, persisting checkpoints at every step boundary."""
    platform = state.platform
    outputs = dict(outputs or {})
    steps = list(steps or [])
    approvals = list(approvals or [])
    approval_log = list(approval_log or [])

    i = max(0, int(start_index))
    while i < len(ordered):
        node = ordered[i]

        # 1) pause requested at a step boundary → checkpoint + stop
        if _pause_requested(platform, workflow_run_id, workspace_id):
            platform.update_workflow_run(
                workflow_run_id,
                workspace_id,
                status="paused",
                result=_result_payload(steps, outputs),
                checkpoint=_checkpoint(
                    next_index=i, outputs=outputs, steps=steps, approvals=approvals,
                    approval_log=approval_log, ordered=ordered, task=task,
                ),
                pause_requested=False,
            )
            return

        # 2) human approval checkpoint → pause *before* executing, await review
        if node.get("require_approval") and node["id"] not in approvals:
            platform.update_workflow_run(
                workflow_run_id,
                workspace_id,
                status="awaiting_approval",
                result=_result_payload(steps, outputs),
                checkpoint=_checkpoint(
                    next_index=i, outputs=outputs, steps=steps, approvals=approvals,
                    approval_log=approval_log, ordered=ordered, task=task,
                    pending_node_id=node["id"], awaiting_approval=True,
                ),
            )
            return

        step = await _execute_step(state, node, task, outputs, workspace_id, user_id)
        steps.append(step)

        if step["status"] != "completed":
            status = "failed" if not any(item["status"] == "completed" for item in steps) else "partial"
            platform.update_workflow_run(
                workflow_run_id,
                workspace_id,
                status=status,
                result=_result_payload(steps, outputs),
                checkpoint=_checkpoint(
                    next_index=i, outputs=outputs, steps=steps, approvals=approvals,
                    approval_log=approval_log, ordered=ordered, task=task,
                    pending_node_id=node["id"],
                ),
                finished=True,
            )
            platform.audit(user_id, workspace_id, "workflow.run", workflow_run_id)
            return

        outputs[node["id"]] = {"answer": step.get("answer", ""), "task_id": step.get("task_id", "")}
        i += 1
        # checkpoint completed progress before the next step
        platform.update_workflow_run(
            workflow_run_id,
            workspace_id,
            checkpoint=_checkpoint(
                next_index=i, outputs=outputs, steps=steps, approvals=approvals,
                approval_log=approval_log, ordered=ordered, task=task,
            ),
            result=_result_payload(steps, outputs),
        )

    platform.update_workflow_run(
        workflow_run_id,
        workspace_id,
        status="completed",
        result=_result_payload(steps, outputs),
        checkpoint=_checkpoint(
            next_index=i, outputs=outputs, steps=steps, approvals=approvals,
            approval_log=approval_log, ordered=ordered, task=task,
        ),
        finished=True,
    )
    platform.audit(user_id, workspace_id, "workflow.run", workflow_run_id)


def checkpoint_of(run: dict[str, Any]) -> dict[str, Any]:
    checkpoint = run.get("checkpoint") or {}
    return checkpoint if isinstance(checkpoint, dict) else {}


def restore_and_spawn(
    state: Any, run: dict[str, Any], *, user_id: str, workspace_id: str, workflow_run_id: str
) -> None:
    """Re-enter ``run_durable_workflow`` from its persisted checkpoint."""
    checkpoint = checkpoint_of(run)
    ordered = checkpoint.get("ordered") or []
    task = str(checkpoint.get("task") or run.get("input_text") or "")
    _spawn(
        run_durable_workflow(
            state,
            workflow_run_id,
            ordered,
            task,
            user_id=user_id,
            workspace_id=workspace_id,
            start_index=int(checkpoint.get("next_index") or 0),
            outputs=checkpoint.get("outputs") or {},
            steps=checkpoint.get("steps") or [],
            approvals=checkpoint.get("approvals") or [],
            approval_log=checkpoint.get("approval_log") or [],
        )
    )


from app.core.events import reset_current_workspace, set_current_workspace


def spawn_fresh(
    state: Any, workflow_run_id: str, ordered: list[dict[str, Any]], task: str, *, user_id: str, workspace_id: str
) -> None:
    async def _wrapped() -> None:
        token = set_current_workspace(workspace_id)
        try:
            await run_durable_workflow(state, workflow_run_id, ordered, task, user_id=user_id, workspace_id=workspace_id)
        finally:
            reset_current_workspace(token)

    _spawn(_wrapped())
