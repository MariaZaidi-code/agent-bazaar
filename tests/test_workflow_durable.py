"""Durable workflows: checkpointing, pause/resume, recover, replay, approvals."""

from __future__ import annotations

import time

import pytest

from app.schemas import TaskResult, TaskStatus
from tests.conftest import register_workspace_user

TASK = "How many students are enrolled in the BS Artificial Intelligence program?"


def _install(client) -> str:
    created = client.post(
        "/api/agents",
        json={
            "name": "Durable step",
            "summary": "Answer from the university database",
            "instructions": "Query the read-only university database.",
            "capabilities": ["university-sql"],
            "visibility": "private",
        },
    )
    assert created.status_code == 200, created.text
    agent_id = created.json()["agent"]["agent_id"]
    assert client.post(f"/api/agents/{agent_id}/publish").status_code == 200
    version_id = client.get(f"/api/agents/{agent_id}").json()["agent"]["version_id"]
    installed = client.post(f"/api/agents/{agent_id}/install", json={"version_id": version_id})
    assert installed.status_code == 200, installed.text
    return installed.json()["installation"]["installation_id"]


def _create(client, name: str, nodes: list[dict]) -> str:
    created = client.post("/api/workflows/graph", json={"name": name, "graph": {"nodes": nodes}})
    assert created.status_code == 200, created.text
    return created.json()["workflow"]["workflow_id"]


def _run(api, workflow_id: str, input_text: str = TASK) -> str:
    response = api.post(f"/api/workflows/{workflow_id}/runs/durable", json={"input": input_text})
    assert response.status_code == 200, response.text
    return response.json()["run"]["workflow_run_id"]


def _wait(api, run_id: str, wanted: set[str], timeout: float = 15.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        response = api.get(f"/api/workflow-runs/{run_id}")
        assert response.status_code == 200, response.text
        body = response.json()
        last = body.get("run") or body
        status = last.get("status")
        if status in wanted:
            return last
        time.sleep(0.05)
    raise AssertionError(f"never reached {wanted}; last={last.get('status')}; run={last}")


async def _ok(*a, **kw) -> TaskResult:
    return TaskResult(task_id="t", task="x", status=TaskStatus.completed, answer="ok")


# --- checkpointed completion + pause / resume -------------------------------


def test_durable_run_checkpoints_every_step(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "checkpoint@test.example")
    installation = _install(api)
    workflow_id = _create(
        api,
        "Checkpoints",
        [
            {"id": "s1", "installation_id": installation, "depends_on": []},
            {"id": "s2", "installation_id": installation, "depends_on": ["s1"]},
            {"id": "s3", "installation_id": installation, "depends_on": ["s2"]},
        ],
    )
    monkeypatch.setattr(api.app.state.services.client, "run", _ok)
    run_id = _run(api, workflow_id)
    run = _wait(api, run_id, {"completed"})
    steps = run["result"]["steps"]
    assert [s["step_id"] for s in steps] == ["s1", "s2", "s3"]
    assert run["result"]["total_duration_ms"] >= 0
    checkpoint = run.get("checkpoint") or {}
    assert checkpoint.get("next_index") == 3
    assert sorted((checkpoint.get("outputs") or {}).keys()) == ["s1", "s2", "s3"]
    assert checkpoint.get("steps") and len(checkpoint["steps"]) == 3


def test_pause_at_step_boundary_and_resume(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "pause@test.example")
    installation = _install(api)
    workflow_id = _create(
        api,
        "Pausable",
        [
            {"id": "s1", "installation_id": installation, "depends_on": []},
            {"id": "s2", "installation_id": installation, "depends_on": ["s1"]},
            {"id": "s3", "installation_id": installation, "depends_on": ["s2"]},
        ],
    )
    calls = {"n": 0}

    async def slow_run(prompt, allowed_tool_ids=None):
        calls["n"] += 1
        import asyncio

        await asyncio.sleep(0.1)
        return TaskResult(task_id=f"t{calls['n']}", task="x", status=TaskStatus.completed, answer=f"answer{calls['n']}")

    monkeypatch.setattr(api.app.state.services.client, "run", slow_run)
    run_id = _run(api, workflow_id)
    pause = api.post(f"/api/workflow-runs/{run_id}/pause")
    assert pause.status_code == 200
    paused = _wait(api, run_id, {"paused"})
    checkpoint = paused.get("checkpoint") or {}
    assert checkpoint.get("next_index") == 1  # first step finished; second not started
    assert len(checkpoint.get("steps") or []) == 1
    assert checkpoint["outputs"].keys() == {"s1"}

    resumed = api.post(f"/api/workflow-runs/{run_id}/resume")
    assert resumed.status_code == 200, resumed.text
    done = _wait(api, run_id, {"completed"})
    step_ids = [s["step_id"] for s in done["result"]["steps"]]
    assert step_ids == ["s1", "s2", "s3"]
    assert len(step_ids) == len(set(step_ids))  # no step re-run or duplicated
    # step 1 was not re-executed
    answers = [s.get("answer") for s in done["result"]["steps"]]
    assert len(set(answers)) == 3


def test_pause_requires_running_status(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "pausereq@test.example")
    installation = _install(api)
    workflow_id = _create(api, "Done", [{"id": "s1", "installation_id": installation, "depends_on": []}])
    monkeypatch.setattr(api.app.state.services.client, "run", _ok)
    run_id = _run(api, workflow_id)
    _wait(api, run_id, {"completed"})
    api.post(f"/api/workflow-runs/{run_id}/pause")
    # pause on completed run must not rewind anything
    again = _wait(api, run_id, {"completed"})
    assert again["result"]["steps"]


# --- recover ----------------------------------------------------------------


def test_recover_failed_run_reuses_completed_steps(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "recover@test.example")
    installation = _install(api)
    workflow_id = _create(
        api,
        "Recoverable",
        [
            {"id": "s1", "installation_id": installation, "depends_on": []},
            {"id": "s2", "installation_id": installation, "depends_on": ["s1"]},
        ],
    )
    calls = {"n": 0}

    async def flaky(prompt, allowed_tool_ids=None):
        calls["n"] += 1
        n = calls["n"]
        if n == 1:
            return TaskResult(task_id="t1", task="x", status=TaskStatus.completed, answer="s1 output")
        if n == 2:
            return TaskResult(task_id="t2", task="x", status=TaskStatus.failed, error="s2 blew up")
        return TaskResult(task_id="t3", task="x", status=TaskStatus.completed, answer="s2 output")

    monkeypatch.setattr(api.app.state.services.client, "run", flaky)
    run_id = _run(api, workflow_id)
    failed = _wait(api, run_id, {"failed", "partial"})
    assert failed["status"] in {"failed", "partial"}
    checkpoint = failed.get("checkpoint") or {}
    assert checkpoint.get("next_index") == 1
    assert checkpoint["outputs"].keys() == {"s1"}
    assert checkpoint.get("pending_node_id") == "s2"
    assert checkpoint["steps"][-1]["status"] == "failed"

    recover = api.post(f"/api/workflow-runs/{run_id}/recover")
    assert recover.status_code == 200, recover.text
    done = _wait(api, run_id, {"completed"})
    steps = done["result"]["steps"]
    assert [s["step_id"] for s in steps] == ["s1", "s2"]  # failed s2 replaced by retry
    assert len([s for s in steps if s["step_id"] == "s1"]) == 1  # s1 not re-run
    assert len([s for s in steps if s["step_id"] == "s2"]) == 1  # failed s2 replaced
    assert steps[-1]["answer"] == "s2 output"
    assert calls["n"] == 3
    assert done["result"]["outputs"]["s1"]["answer"] == "s1 output"


# --- replay -----------------------------------------------------------------


def test_replay_reexecutes_recorded_run_as_new_run(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "replay@test.example")
    installation = _install(api)
    workflow_id = _create(api, "Replayable", [{"id": "s1", "installation_id": installation, "depends_on": []}])
    calls = {"n": 0}

    async def counting(prompt, allowed_tool_ids=None):
        calls["n"] += 1
        return TaskResult(task_id=f"t{calls['n']}", task="x", status=TaskStatus.completed, answer=f"run {calls['n']}")

    monkeypatch.setattr(api.app.state.services.client, "run", counting)
    run_id = _run(api, workflow_id, input_text=TASK)
    original = _wait(api, run_id, {"completed"})
    original_result = original["result"]

    replay = api.post(f"/api/workflow-runs/{run_id}/replay")
    assert replay.status_code == 200, replay.text
    new_run_id = replay.json()["run"]["workflow_run_id"]
    assert new_run_id != run_id
    assert replay.json()["run"]["replays"] == run_id
    replayed = _wait(api, new_run_id, {"completed"})
    assert replayed["version_id"] == original["version_id"]
    assert replayed["input_text"] == original["input_text"]
    # original preserved
    original_again = api.get(f"/api/workflow-runs/{run_id}").json()["run"]
    assert original_again["result"] == original_result
    assert calls["n"] == 2  # replay re-executed, not reused output


# --- human approval ---------------------------------------------------------


def test_human_approval_checkpoint_approve(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "approve@test.example")
    installation = _install(api)
    workflow_id = _create(
        api,
        "Approvals",
        [
            {"id": "prep", "installation_id": installation, "depends_on": []},
            {"id": "sensitive", "installation_id": installation, "depends_on": ["prep"], "require_approval": True},
            {"id": "finish", "installation_id": installation, "depends_on": ["sensitive"]},
        ],
    )
    monkeypatch.setattr(api.app.state.services.client, "run", _ok)
    run_id = _run(api, workflow_id)
    waiting = _wait(api, run_id, {"awaiting_approval"})
    checkpoint = waiting.get("checkpoint") or {}
    assert checkpoint.get("pending_node_id") == "sensitive"
    assert checkpoint.get("next_index") == 1
    assert checkpoint["outputs"].keys() == {"prep"}
    # sensitive + finish not executed
    assert [s["step_id"] for s in checkpoint.get("steps") or []] == ["prep"]

    approve = api.post(f"/api/workflow-runs/{run_id}/approve", json={"note": "looks safe"})
    assert approve.status_code == 200, approve.text
    done = _wait(api, run_id, {"completed"})
    assert [s["step_id"] for s in done["result"]["steps"]] == ["prep", "sensitive", "finish"]
    checkpoint = done.get("checkpoint") or {}
    log = checkpoint.get("approval_log") or []
    assert any(entry.get("node_id") == "sensitive" and entry.get("action") == "approved" for entry in log)
    assert any(entry.get("note") == "looks safe" for entry in log)
    # audit
    audit = api.get("/api/audit").json()["entries"]
    assert any(entry.get("action") == "workflow.approve" for entry in audit)


def test_human_approval_checkpoint_reject(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "reject@test.example")
    installation = _install(api)
    workflow_id = _create(
        api,
        "Rejections",
        [
            {"id": "prep", "installation_id": installation, "depends_on": []},
            {"id": "sensitive", "installation_id": installation, "depends_on": ["prep"], "require_approval": True},
            {"id": "finish", "installation_id": installation, "depends_on": ["sensitive"]},
        ],
    )
    calls = {"n": 0}

    async def counting(prompt, allowed_tool_ids=None):
        calls["n"] += 1
        return TaskResult(task_id="t", task="x", status=TaskStatus.completed, answer="ok")

    monkeypatch.setattr(api.app.state.services.client, "run", counting)
    run_id = _run(api, workflow_id)
    _wait(api, run_id, {"awaiting_approval"})
    n_before = calls["n"]

    reject = api.post(f"/api/workflow-runs/{run_id}/reject", json={"note": "too risky"})
    assert reject.status_code == 200, reject.text
    run = _wait(api, run_id, {"rejected"})
    checkpoint = run.get("checkpoint") or {}
    log = checkpoint.get("approval_log") or []
    assert any(entry.get("node_id") == "sensitive" and entry.get("action") == "rejected" for entry in log)
    rejection = run["result"].get("rejection") or {}
    assert rejection.get("node_id") == "sensitive"
    assert rejection.get("note") == "too risky"
    # only "prep" ran; sensitive + finish were never executed
    assert calls["n"] == n_before
    assert [s["step_id"] for s in run["result"]["steps"]] == ["prep"]
    assert run["result"].get("outputs", {}).keys() == {"prep"}


def test_approve_and_reject_require_awaiting_approval(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "approvalstate@test.example")
    installation = _install(api)
    workflow_id = _create(api, "State", [{"id": "s1", "installation_id": installation, "depends_on": []}])
    monkeypatch.setattr(api.app.state.services.client, "run", _ok)
    run_id = _run(api, workflow_id)
    _wait(api, run_id, {"completed"})
    assert api.post(f"/api/workflow-runs/{run_id}/approve").status_code == 409
    assert api.post(f"/api/workflow-runs/{run_id}/reject").status_code == 409


# --- scoping ----------------------------------------------------------------


def test_durable_endpoints_are_scoped_and_gated(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "owner@test.example")
    installation = _install(api)
    workflow_id = _create(api, "Scope", [{"id": "s1", "installation_id": installation, "depends_on": []}])
    monkeypatch.setattr(api.app.state.services.client, "run", _ok)
    run_id = _run(api, workflow_id)
    _wait(api, run_id, {"completed"})

    # verbs on a completed run are conflicts, replay is allowed but scoped
    for verb in ("resume", "recover", "approve", "reject"):
        assert api.post(f"/api/workflow-runs/{run_id}/{verb}").status_code == 409
    api.post("/api/auth/logout")
    assert api.post(f"/api/workflow-runs/{run_id}/replay").status_code == 401
    assert api.post(f"/api/workflows/{workflow_id}/runs/durable", json={"input": TASK}).status_code == 401
    register_workspace_user(api, "stranger@test.example")
    assert api.post(f"/api/workflow-runs/{run_id}/replay").status_code == 404
    assert api.post(f"/api/workflow-runs/{run_id}/pause").status_code == 404
    assert api.post(f"/api/workflow-runs/{run_id}/approve").status_code == 404
