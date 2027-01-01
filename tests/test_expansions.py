"""Phases 3-8 expansions: skill bindings, teams, memory/approvals,
agent versions + per-version evaluation, workflow templates/triggers,
and the debugger surface (rerun/purge/tokens). Everything runs on the
existing registries/runtime; execution is faked only where the test
harness already fakes client.run (workflow durable tests do the same).
"""
from __future__ import annotations

import hashlib
import hmac
import json
import time

import pytest

from app.schemas import TaskMetrics, TaskResult, TaskStatus
from tests.conftest import register_workspace_user


# --------------------------------------------------------------------- helpers

def _agent(api, name: str, capabilities: list[str], instructions: str = "Do the work.") -> dict:
    r = api.post("/api/agents", json={
        "name": name, "summary": f"{name} summary", "instructions": instructions,
        "capabilities": capabilities, "visibility": "private",
    })
    assert r.status_code == 200, r.text
    return r.json()["agent"]


def _install(api, agent_id: str) -> str:
    assert api.post(f"/api/agents/{agent_id}/publish").status_code == 200
    version_id = api.get(f"/api/agents/{agent_id}").json()["agent"]["version_id"]
    r = api.post(f"/api/agents/{agent_id}/install", json={"version_id": version_id})
    assert r.status_code == 200, r.text
    return r.json()["installation"]["installation_id"]


def _workflow(api, name: str, nodes: list[dict]) -> str:
    r = api.post("/api/workflows/graph", json={"name": name, "graph": {"nodes": nodes}})
    assert r.status_code == 200, r.text
    return r.json()["workflow"]["workflow_id"]


def _wait(api, run_id: str, wanted: set[str], timeout: float = 20.0) -> dict:
    deadline = time.time() + timeout
    last: dict = {}
    while time.time() < deadline:
        r = api.get(f"/api/workflow-runs/{run_id}")
        assert r.status_code == 200, r.text
        last = r.json().get("run") or {}
        if last.get("status") in wanted:
            return last
        time.sleep(0.05)
    raise AssertionError(f"never reached {wanted}; last={last.get('status')}")


_counter = {"n": 0}


async def _ok_run(prompt, allowed_tool_ids=None, document_ids=None, **_kw) -> TaskResult:
    _counter["n"] += 1
    return TaskResult(
        task_id=f"task_fake_{_counter['n']}", task=str(prompt),
        status=TaskStatus.completed, answer="ok evidence",
        metrics=TaskMetrics(tokens=7),
    )


# ------------------------------------------------------------- Phase 3: skills

def test_skill_bindings_reuse_and_upgrade_propagation(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "skills-bind@test.example")
    skill = api.post("/api/skills", json={
        "name": "Repo researcher", "instructions": "Search repositories carefully.",
        "summary": "ve", "capabilities": ["github-search"], "version": "1.0.0",
        "visibility": "private",
    }).json()["skill"]
    sid = skill["skill_id"]
    a1 = api.post(f"/api/skills/{sid}/create-agent", json={}).json()["agent"]
    a2 = api.post(f"/api/skills/{sid}/create-agent", json={"name": "Second researcher"}).json()["agent"]

    bound = api.get(f"/api/skills/{sid}/agents").json()
    assert bound["count"] == 2
    listed = {s["skill_id"]: s for s in api.get("/api/skills").json()["skills"]}
    assert listed[sid]["agent_count"] == 2

    v2 = api.post(f"/api/skills/{sid}/versions", json={
        "version": "1.1.0", "instructions": "Search repositories and papers.",
        "capabilities": ["github-search", "arxiv-search"], "changelog": "added papers",
    })
    assert v2.status_code == 200, v2.text
    upgraded = api.post(f"/api/skills/{sid}/upgrade", json={"version": "1.1.0"})
    assert upgraded.status_code == 200, upgraded.text
    assert upgraded.json()["installation"]["agents_updated"] == 2

    for agent_id in (a1["agent_id"], a2["agent_id"]):
        current = api.get(f"/api/agents/{agent_id}").json()["agent"]
        assert current["instructions"] == "Search repositories and papers."
        assert set(current["capabilities"]) == {"github-search", "arxiv-search"}

    # The skill now backs a real 2-agent DAG (Phase 3 acceptance).
    i1, i2 = _install(api, a1["agent_id"]), _install(api, a2["agent_id"])
    wf = _workflow(api, "Skill reuse DAG", [
        {"id": "a1", "installation_id": i1, "depends_on": []},
        {"id": "a2", "installation_id": i2, "depends_on": ["a1"]},
    ])
    monkeypatch.setattr(api.app.state.services.client, "run", _ok_run)
    run = api.post(f"/api/workflows/{wf}/runs", json={"input": "Search GitHub repositories for langgraph"})
    assert run.status_code == 200, run.text
    steps = run.json()["run"]["steps"]
    assert {s["step_id"] for s in steps} == {"a1", "a2"}
    assert all("tokens" in s for s in steps)


# -------------------------------------------------------------- Phase 4: teams

def test_team_crud_and_coordinator_run(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "teams@test.example")
    coord = _agent(api, "Team Coordinator", ["github-search"])
    member = _agent(api, "Repo Scout", ["github-search"])
    created = api.post("/api/teams", json={
        "name": "Repo squad", "coordinator_agent_id": coord["agent_id"],
        "members": [{"agent_id": member["agent_id"], "role": "Research", "capability": "SearchRepositories"}],
    })
    assert created.status_code == 200, created.text
    team = created.json()["team"]
    assert team["members"][0]["name"] == "Repo Scout"

    listed = api.get("/api/teams").json()["teams"]
    assert any(t["team_id"] == team["team_id"] for t in listed)

    monkeypatch.setattr(api.app.state.services.client, "run", _ok_run)
    run = api.post("/api/coordinator/run", json={
        "task": "Search GitHub repositories for langgraph", "team_id": team["team_id"],
    })
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["team_id"] == team["team_id"]
    assert any(h.get("member_agent_id") == member["agent_id"] for h in body["handoffs"])
    msgs = api.get(f"/api/tasks/{body['task_id']}/messages").json()["messages"]
    assert msgs, "team run must persist A2A messages"


# ------------------------------------------- Phase 5: memory + approval queue

def test_agent_memory_upload_scoping_and_run_union(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "memory@test.example")
    agent = _agent(api, "Memory Agent", ["document-qa"])
    installation_id = _install(api, agent["agent_id"])

    up = api.post(
        "/api/documents",
        files={"file": ("otters.txt", b"The river otters of the valley number forty two and fish at dawn.", "text/plain")},
        data={"agent_id": agent["agent_id"], "scope": "agent"},
    )
    assert up.status_code == 200, up.text
    doc = up.json()["document"]
    assert doc["agent_id"] == agent["agent_id"] and doc["scope"] == "agent"

    scoped = api.get(f"/api/documents?agent_id={agent['agent_id']}").json()["documents"]
    assert [d["document_id"] for d in scoped] == [doc["document_id"]]
    other = api.get("/api/documents?agent_id=agent_unrelated").json()["documents"]
    assert other == []

    captured: dict = {}

    async def _capture(prompt, allowed_tool_ids=None, document_ids=None, **kw):
        captured["document_ids"] = list(document_ids or [])
        return TaskResult(task_id="task_mem", task=str(prompt), status=TaskStatus.completed, answer="42 otters")

    monkeypatch.setattr(api.app.state.services.client, "run", _capture)
    run = api.post(f"/api/installations/{installation_id}/runs", json={"task": "How many otters are there?"})
    assert run.status_code == 200, run.text
    assert doc["document_id"] in captured["document_ids"]


def test_approvals_queue_and_sync_guard(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "approvals@test.example")
    installation = _install(api, _agent(api, "Gated", ["university-sql"])["agent_id"])
    wf = _workflow(api, "Gated flow", [
        {"id": "prep", "installation_id": installation, "depends_on": []},
        {"id": "sensitive", "installation_id": installation, "depends_on": ["prep"], "require_approval": True},
    ])
    # Sync path refuses approval-gated graphs (no silent bypass).
    refused = api.post(f"/api/workflows/{wf}/runs", json={"input": "run it please"})
    assert refused.status_code == 409, refused.text
    assert "durable" in refused.text

    monkeypatch.setattr(api.app.state.services.client, "run", _ok_run)
    started = api.post(f"/api/workflows/{wf}/runs/durable", json={"input": "run it please"})
    assert started.status_code == 200, started.text
    run_id = started.json()["run"]["workflow_run_id"]
    _wait(api, run_id, {"awaiting_approval"})

    queue = api.get("/api/approvals").json()
    assert queue["count"] >= 1
    entry = next(a for a in queue["approvals"] if a["workflow_run_id"] == run_id)
    assert entry["pending_node_id"] == "sensitive"

    assert api.post(f"/api/workflow-runs/{run_id}/approve", json={}).status_code == 200
    done = _wait(api, run_id, {"completed"})
    assert [s["step_id"] for s in done["result"]["steps"]] == ["prep", "sensitive"]


def test_restricted_tools_auto_gate(api) -> None:
    register_workspace_user(api, "restricted@test.example")
    installation = _install(api, _agent(api, "AutoGate", ["university-sql"])["agent_id"])
    wf = _workflow(api, "Auto gated", [
        {"id": "only", "installation_id": installation, "depends_on": [],
         "config": {"permissions": {"restricted_tools": ["university-sql"]}}},
    ])
    graphs = api.get("/api/workflows/graph").json()["workflows"]
    graph = next(g for g in graphs if g["workflow_id"] == wf)
    node = next(n for n in graph["graph"]["nodes"] if n["id"] == "only")
    assert node["require_approval"] is True


# ------------------------------------------- Phase 6: versions + evaluations

def test_agent_versions_rollback_and_compare(api) -> None:
    register_workspace_user(api, "versions@test.example")
    agent = _agent(api, "Versioned", ["github-search"], instructions="Version one instructions.")
    v1 = agent["version_id"]
    patched = api.patch(f"/api/agents/{agent['agent_id']}", json={"instructions": "Version two instructions."})
    assert patched.status_code == 200, patched.text

    versions = api.get(f"/api/agents/{agent['agent_id']}/versions").json()["versions"]
    assert len(versions) == 2
    v2 = next(v for v in versions if v["version_id"] != v1)

    cmp = api.get(
        f"/api/agents/{agent['agent_id']}/versions/compare?a={v1}&b={v2['version_id']}"
    ).json()
    assert cmp["diff"]["instructions_changed"] is True

    rolled = api.post(f"/api/agents/{agent['agent_id']}/versions/{v1}/rollback", json={})
    assert rolled.status_code == 200, rolled.text
    current = api.get(f"/api/agents/{agent['agent_id']}").json()["agent"]
    assert current["instructions"] == "Version one instructions."
    assert current["version"] == 3  # copy landed as a NEW draft, v1/v2 intact


def test_agent_version_evaluation_and_compare(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "evalver@test.example")
    agent = _agent(api, "Evaluated", ["github-search", "arxiv-search"])
    _install(api, agent["agent_id"])
    agent_now = api.get(f"/api/agents/{agent['agent_id']}").json()["agent"]
    v1_id = agent_now["version_id"]

    async def _eval_run(prompt, allowed_tool_ids=None, document_ids=None, **kw):
        _counter["n"] += 1
        ok = "arXiv" not in str(prompt)
        return TaskResult(
            task_id=f"task_eval_{_counter['n']}", task=str(prompt),
            status=TaskStatus.completed if ok else TaskStatus.failed,
            answer="evidence" if ok else "", error="" if ok else "no papers found",
            metrics=TaskMetrics(tokens=11),
        )

    monkeypatch.setattr(api.app.state.services.client, "run", _eval_run)
    first = api.post("/api/evaluations/agent", json={"agent_id": agent["agent_id"], "version_id": v1_id})
    assert first.status_code == 200, first.text
    assert first.json()["metrics"]["tested"] == 2
    assert first.json()["metrics"]["pass_rate"] == 0.5

    # v2 drops arxiv -> evaluated on its own contract only.
    api.patch(f"/api/agents/{agent['agent_id']}", json={"capabilities": ["github-search"]})
    assert api.post(f"/api/agents/{agent['agent_id']}/publish").status_code == 200
    v2_id = api.get(f"/api/agents/{agent['agent_id']}").json()["agent"]["version_id"]
    second = api.post("/api/evaluations/agent", json={"agent_id": agent["agent_id"], "version_id": v2_id})
    assert second.status_code == 200, second.text
    assert second.json()["metrics"]["tested"] == 1

    compared = api.get(
        f"/api/evaluations/compare?agent_id={agent['agent_id']}&a={v1_id}&b={v2_id}"
    )
    assert compared.status_code == 200, compared.text
    assert compared.json()["delta_pass_rate"] == 0.5

    history = api.get(f"/api/evaluations/history?agent_id={agent['agent_id']}").json()
    assert history["count"] >= 2

    # Comparing two runs by run_id works even when both use the same version.
    run_ids = [row["run_id"] for row in history["history"]]
    by_run = api.get(
        f"/api/evaluations/compare?agent_id={agent['agent_id']}&a={run_ids[-1]}&b={run_ids[0]}"
    )
    assert by_run.status_code == 200, by_run.text
    assert by_run.json()["a"]["run_id"] == run_ids[-1]
    assert by_run.json()["b"]["run_id"] == run_ids[0]


def test_installed_public_agent_can_be_evaluated_by_another_workspace(api, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "public-owner@test.example")
    created = api.post("/api/agents", json={
        "name": "Public Evaluated", "summary": "Public agent summary",
        "instructions": "Do the work.", "capabilities": ["github-search"],
        "visibility": "public",
    })
    assert created.status_code == 200, created.text
    agent_id = created.json()["agent"]["agent_id"]
    assert api.post(f"/api/agents/{agent_id}/publish").status_code == 200

    # Another workspace installs the published public agent and evaluates it.
    register_workspace_user(api, "public-installer@test.example")
    installed = api.post(f"/api/agents/{agent_id}/install", json={})
    assert installed.status_code == 200, installed.text
    assert any(a["agent_id"] == agent_id for a in api.get("/api/agents").json()["agents"])
    versions = api.get(f"/api/agents/{agent_id}/versions")
    assert versions.status_code == 200, versions.text
    assert len(versions.json()["versions"]) >= 1

    monkeypatch.setattr(api.app.state.services.client, "run", _ok_run)
    result = api.post("/api/evaluations/agent", json={"agent_id": agent_id})
    assert result.status_code == 200, result.text
    assert result.json()["metrics"]["tested"] == 1


def test_installed_agent_stays_evaluable_after_owner_makes_it_private(api) -> None:
    register_workspace_user(api, "private-owner@test.example")
    created = api.post("/api/agents", json={
        "name": "Installed Private Later", "summary": "Public then private",
        "instructions": "Do the work.", "capabilities": ["github-search"],
        "visibility": "public",
    })
    agent_id = created.json()["agent"]["agent_id"]
    assert api.post(f"/api/agents/{agent_id}/publish").status_code == 200

    register_workspace_user(api, "private-installer@test.example")
    assert api.post(f"/api/agents/{agent_id}/install", json={}).status_code == 200

    assert api.post("/api/auth/login", json={"email": "private-owner@test.example", "password": "correct-horse"}).status_code == 200
    assert api.patch(f"/api/agents/{agent_id}", json={"visibility": "private"}).status_code == 200
    assert api.post("/api/auth/login", json={"email": "private-installer@test.example", "password": "correct-horse"}).status_code == 200

    versions = api.get(f"/api/agents/{agent_id}/versions")
    assert versions.status_code == 200, versions.text
    assert len(versions.json()["versions"]) == 1


# --------------------------------------------- Phase 7: templates + triggers

def test_workflow_template_publish_install(api) -> None:
    register_workspace_user(api, "templates@test.example")
    installation = _install(api, _agent(api, "Tpl", ["university-sql"])["agent_id"])
    wf = _workflow(api, "Template source", [{"id": "only", "installation_id": installation, "depends_on": []}])

    pub = api.post(f"/api/workflows/{wf}/publish-template", json={"visibility": "workspace", "category": "research"})
    assert pub.status_code == 200, pub.text

    listed = api.get("/api/workflow-templates").json()["templates"]
    assert any(t["workflow_id"] == wf for t in listed)

    installed = api.post(f"/api/workflow-templates/{wf}/install")
    assert installed.status_code == 200, installed.text
    new_id = installed.json()["workflow"]["workflow_id"]
    assert new_id != wf
    assert "(template)" in installed.json()["workflow"]["name"]


def test_schedule_history_and_inbound_webhook(api) -> None:
    register_workspace_user(api, "triggers@test.example")
    installation = _install(api, _agent(api, "Triggerable", ["university-sql"])["agent_id"])
    wf = _workflow(api, "Trigger flow", [{"id": "only", "installation_id": installation, "depends_on": []}])

    created = api.post("/api/schedules", json={
        "task": "How many students are enrolled?", "cadence": "daily", "workflow_id": wf,
    })
    assert created.status_code == 200, created.text
    schedule_id = created.json()["schedule"]["schedule_id"] if "schedule" in created.json() else created.json()["schedule_id"]

    schedules = api.get("/api/schedules").json()["schedules"]
    row = next(s for s in schedules if s["schedule_id"] == schedule_id)
    secret = row["trigger_secret"]
    assert secret

    # Bad signature is refused before anything executes.
    bad = api.post(
        f"/api/webhooks/inbound/{schedule_id}", content=b"{}",
        headers={"X-AgentBazaar-Signature": "sha256=deadbeef"},
    )
    assert bad.status_code == 401

    body = json.dumps({"event": "manual-test", "issue": 7}).encode()
    sig = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    fired = api.post(
        f"/api/webhooks/inbound/{schedule_id}", content=body,
        headers={"X-AgentBazaar-Signature": f"sha256={sig}", "Content-Type": "application/json"},
    )
    assert fired.status_code == 200, fired.text
    assert fired.json()["workflow_run_id"]

    schedules = api.get("/api/schedules").json()["schedules"]
    row = next(s for s in schedules if s["schedule_id"] == schedule_id)
    assert row["last_run_at"] and row["last_status"]
    assert row["last_result_id"] == fired.json()["workflow_run_id"]


# ------------------------------------------------- Phase 8: rerun / purge / tokens

def test_task_rerun_and_delete(api) -> None:
    register_workspace_user(api, "rerun@test.example")
    created = api.post("/api/tasks", json={"task": "Search GitHub repositories for langgraph"})
    assert created.status_code == 200, created.text
    task_id = created.json()["task_id"]
    fetched = api.get(f"/api/tasks/{task_id}")
    assert fetched.status_code == 200
    assert isinstance((fetched.json().get("metrics") or {}).get("tokens", 0), int)

    rerun = api.post(f"/api/tasks/{task_id}/rerun")
    assert rerun.status_code == 200, rerun.text
    new_id = rerun.json()["run"]["task_id"]
    assert new_id != task_id and rerun.json()["rerun_of"] == task_id

    assert api.delete(f"/api/tasks/{task_id}").status_code == 200
    assert api.get(f"/api/tasks/{task_id}").status_code == 404
    # rerun survived the purge of the original
    assert api.get(f"/api/tasks/{new_id}").status_code == 200
