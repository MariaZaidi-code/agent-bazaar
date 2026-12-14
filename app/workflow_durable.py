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
    """Run one node via the shared typed-node executor (``app.workflow_nodes``).

    Durability (checkpointing, pause/resume, approval, bounded retry policy)
    stays here; per-node execution is delegated so synchronous and durable
    runs behave identically for every node type.
    """
    from app.workflow_nodes import execute_node

    try:
        return await execute_node(state, node, task, outputs, workspace_id=workspace_id, user_id=user_id)
    except Exception as exc:  # never crash the run loop — record the failure honestly
        return {
            "step_id": str(node.get("id", "")),
            "type": str(node.get("type") or "agent"),
            "agent": str(node.get("id", "")),
            "task_id": "",
            "status": "failed",
            "answer": "",
            "error": f"{type(exc).__name__}: {exc}",
            "input": {"depends_on": list(node.get("depends_on") or [])},
            "output": {"error": f"{type(exc).__name__}: {exc}"},
            "attempts": 0,
            "max_attempts": 1,
            "started_at": _iso(),
            "finished_at": _iso(),
            "duration_ms": 0,
        }


def _blocked_step(node: dict[str, Any], deps: list[str], blocker: str, blocker_status: str) -> dict[str, Any]:
    """Record for a step not executed because an upstream step failed/blocked.

    Same record shape as the synchronous engine's blocked records, so the UI
    and recovery see one vocabulary across engines.
    """
    now = _iso()
    retries = max(0, min(3, int(node.get("retries", 0) or 0)))
    node_type = str(node.get("type") or "agent")
    return {
        "step_id": str(node.get("id", "")),
        "type": node_type,
        "agent": str(node.get("name") or node.get("label") or node.get("id") or ""),
        "task_id": "",
        "status": "blocked",
        "answer": "",
        "error": f"Blocked: upstream step {blocker} {blocker_status}.",
        "input": {"depends_on": deps},
        "output": {"node_type": node_type, "error": "blocked"},
        "started_at": now,
        "finished_at": now,
        "duration_ms": 0,
        "attempts": 0,
        "max_attempts": 1 + retries,
        "retries": 0,
    }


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
    # Records already persisted (recovery re-entry): reuse, never re-run.
    recorded = {str(item.get("step_id")) for item in steps}
    # Status per node so descendants of a failure can be blocked honestly.
    statuses = {str(item.get("step_id")): str(item.get("status") or "") for item in steps}
    while i < len(ordered):
        node = ordered[i]
        node_id = str(node.get("id") or "")

        # 0) already recorded (recovery re-entry) → reuse it, move on.
        if node_id in recorded:
            i += 1
            continue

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

        # 3) descendants of a failed/blocked step are blocked — never
        #    executed with missing inputs — while independent branches
        #    (all dependencies completed) keep running.
        deps = [str(dep) for dep in (node.get("depends_on") or [])]
        unmet = [dep for dep in deps if statuses.get(dep) in ("failed", "blocked")]
        if unmet:
            steps.append(_blocked_step(node, deps, unmet[0], statuses[unmet[0]]))
            statuses[node_id] = "blocked"
            recorded.add(node_id)
            i += 1
            platform.update_workflow_run(
                workflow_run_id,
                workspace_id,
                checkpoint=_checkpoint(
                    next_index=i, outputs=outputs, steps=steps, approvals=approvals,
                    approval_log=approval_log, ordered=ordered, task=task,
                ),
                result=_result_payload(steps, outputs),
            )
            continue

        step = await _execute_step(state, node, task, outputs, workspace_id, user_id)
        steps.append(step)
        statuses[node_id] = str(step.get("status") or "")
        recorded.add(node_id)

        if step["status"] not in ("completed", "skipped"):
            # A failed step produced no usable value — never recorded in
            # outputs, so recovery cannot mistake it for a result. Record
            # it and keep going: only its descendants are blocked (above);
            # independent branches still execute. The terminal status below
            # reflects every failure in the run.
            i += 1
            platform.update_workflow_run(
                workflow_run_id,
                workspace_id,
                checkpoint=_checkpoint(
                    next_index=i, outputs=outputs, steps=steps, approvals=approvals,
                    approval_log=approval_log, ordered=ordered, task=task,
                    pending_node_id=node_id,
                ),
                result=_result_payload(steps, outputs),
            )
            continue

        outputs[node["id"]] = step.get("output") or {
            "answer": step.get("answer", ""),
            "task_id": step.get("task_id", ""),
        }

        if step["status"] == "skipped":
            # A closed condition branch: record the skip and keep going —
            # nodes outside that branch still execute.
            i += 1
            platform.update_workflow_run(
                workflow_run_id,
                workspace_id,
                checkpoint=_checkpoint(
                    next_index=i, outputs=outputs, steps=steps, approvals=approvals,
                    approval_log=approval_log, ordered=ordered, task=task,
                ),
                result=_result_payload(steps, outputs),
            )
            continue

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

    failed_ids = {str(item.get("step_id")) for item in steps if item.get("status") == "failed"}
    has_failure = bool(failed_ids) or any(str(item.get("status")) == "blocked" for item in steps)
    if has_failure:
        # Same contract as the synchronous engine: ``failed`` when nothing
        # completed, ``partial`` when some steps completed around a failure.
        status = "partial" if any(item.get("status") == "completed" for item in steps) else "failed"
        # Recovery restarts at the first failed step; /recover drops its
        # record plus the blocked records of its descendants.
        resume_index = next(
            (idx for idx, nd in enumerate(ordered) if str(nd.get("id")) in failed_ids), i
        )
        pending = next(
            (str(item.get("step_id")) for item in steps if item.get("status") == "failed"), ""
        )
    else:
        status, resume_index, pending = "completed", i, ""
    platform.update_workflow_run(
        workflow_run_id,
        workspace_id,
        status=status,
        result=_result_payload(steps, outputs),
        checkpoint=_checkpoint(
            next_index=resume_index, outputs=outputs, steps=steps, approvals=approvals,
            approval_log=approval_log, ordered=ordered, task=task,
            pending_node_id=pending,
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
