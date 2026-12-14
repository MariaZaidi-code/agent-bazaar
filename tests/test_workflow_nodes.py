"""Scenario D: typed workflow nodes (input/tool/api/knowledge/condition/merge/
auditor/parallel/output/agent) — validation, shared execution, per-node I/O.

Everything runs against the real backend: the shared executor in
``app.workflow_nodes`` is what both the synchronous run loop and the durable
checkpointed engine call, so these tests exercise the production path.
"""
from __future__ import annotations

import time

import pytest

from app.config import Settings
from app.main import create_app
from app.services import build_services
from tests.conftest import BrowserTestClient, register_workspace_user

TASK = "What is the forecast for Lahore?"


@pytest.fixture()
def client(tmp_path):
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    app = create_app(settings)
    app.state.services = build_services(settings)
    with BrowserTestClient(app) as test_client:
        register_workspace_user(test_client, email="workflow-nodes@test.example")
        yield test_client


def _create(client: BrowserTestClient, name: str, nodes: list[dict]) -> str:
    created = client.post("/api/workflows/graph", json={"name": name, "graph": {"nodes": nodes}})
    assert created.status_code == 200, created.text
    return created.json()["workflow"]["workflow_id"]


def _errors(response) -> list[str]:
    detail = response.json()["detail"]
    errors = detail["errors"] if isinstance(detail, dict) else detail
    return [str(item) for item in errors]


def _weather_tool_nodes() -> list[dict]:
    return [
        {"id": "in", "type": "input", "depends_on": []},
        {
            "id": "wx",
            "type": "tool",
            "depends_on": ["in"],
            "config": {
                "tool_id": "open-meteo-forecast",
                "params": {"coordinates": {"latitude": 31.52, "longitude": 74.359}},
            },
        },
        {"id": "out", "type": "output", "depends_on": ["wx"]},
    ]


# ---------------------------------------------------------------- validation


def test_typed_graph_validates_and_roundtrips(client):
    workflow_id = _create(client, "Typed chain", _weather_tool_nodes())
    response = client.post(f"/api/workflows/{workflow_id}/validate")
    assert response.status_code == 200
    body = response.json()
    assert body["valid"] is True, body["errors"]
    assert body["errors"] == []

    stored = client.get(f"/api/workflows/graph").json()
    graph = next(w for w in stored["workflows"] if w["workflow_id"] == workflow_id)
    types = [n["type"] for n in graph["graph"]["nodes"]]
    assert types == ["input", "tool", "output"]
    tool_node = next(n for n in graph["graph"]["nodes"] if n["id"] == "wx")
    assert tool_node["config"]["tool_id"] == "open-meteo-forecast"


def test_validation_rejects_unknown_node_type(client):
    response = client.post("/api/workflows/graph", json={"name": "Bad type", "graph": {"nodes": [{"id": "a", "type": "teleport"}]}})
    assert response.status_code == 422
    assert "unknown type" in " ".join(_errors(response)).lower()


def test_validation_rejects_tool_node_without_tool(client):
    response = client.post("/api/workflows/graph", json={"name": "No tool", "graph": {"nodes": [{"id": "a", "type": "tool", "config": {}}]}})
    assert response.status_code == 422
    assert "select a tool" in " ".join(_errors(response)).lower()


def test_validation_rejects_unknown_tool_reference(client):
    response = client.post(
        "/api/workflows/graph",
        json={"name": "Ghost tool", "graph": {"nodes": [{"id": "a", "type": "tool", "config": {"tool_id": "no-such-tool"}}]}},
    )
    assert response.status_code == 422
    assert "unknown tool" in " ".join(_errors(response)).lower()


def test_validation_rejects_condition_without_value(client):
    response = client.post(
        "/api/workflows/graph",
        json={"name": "Bad condition", "graph": {"nodes": [{"id": "a", "type": "condition", "config": {"operator": "contains", "value": ""}}]}},
    )
    assert response.status_code == 422
    assert "needs a value" in " ".join(_errors(response)).lower()


def test_validation_rejects_parallel_without_operations(client):
    response = client.post(
        "/api/workflows/graph",
        json={"name": "Bad parallel", "graph": {"nodes": [{"id": "a", "type": "parallel", "config": {}}]}},
    )
    assert response.status_code == 422
    assert "operation" in " ".join(_errors(response)).lower()


# --------------------------------------------------------------- sync runs


def test_sync_run_executes_typed_nodes_with_io(client):
    workflow_id = _create(client, "Typed run", _weather_tool_nodes())
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    assert run["status"] == "completed", run

    steps = run["steps"]
    assert [s["step_id"] for s in steps] == ["in", "wx", "out"]
    assert [s["type"] for s in steps] == ["input", "tool", "output"]
    for step in steps:
        assert step["status"] == "completed", step
        assert "input" in step and "output" in step
        assert isinstance(step["input"], dict) and isinstance(step["output"], dict)
        assert step["duration_ms"] >= 0

    assert steps[0]["output"]["node_type"] == "input"
    assert steps[0]["answer"] == TASK
    assert steps[1]["output"]["node_type"] == "tool"
    assert steps[1]["output"]["tool_id"] == "open-meteo-forecast"
    assert steps[1]["output"]["data"], steps[1]["output"]
    assert steps[2]["output"]["node_type"] == "output"
    assert steps[2]["answer"].strip()


def test_failed_node_stops_downstream(client):
    client.app.state.services.providers.force_failure("open-meteo-forecast", times=1)
    workflow_id = _create(client, "Failure stop", _weather_tool_nodes())
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    steps = {step["step_id"]: step for step in run["steps"]}
    assert steps["wx"]["status"] == "failed"
    # Downstream never executes, but is persisted as blocked naming the failure.
    assert steps["out"]["status"] == "blocked", "a failed node must not trigger downstream steps"
    assert "wx" in steps["out"]["error"]
    assert run["status"] == "partial"


def test_diamond_graph_executes_join_once(client):
    nodes = [
        {"id": "in", "type": "input", "depends_on": []},
        {
            "id": "a",
            "type": "tool",
            "depends_on": ["in"],
            "config": {"tool_id": "uuid-generate", "params": {"count": 1}},
        },
        {
            "id": "b",
            "type": "tool",
            "depends_on": ["in"],
            "config": {"tool_id": "uuid-generate", "params": {"count": 2}},
        },
        {"id": "merge", "type": "merge", "depends_on": ["a", "b"]},
        {"id": "out", "type": "output", "depends_on": ["merge"]},
    ]
    workflow_id = _create(client, "Diamond join", nodes)
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": "Generate identifiers."})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    assert run["status"] == "completed", run
    step_ids = [step["step_id"] for step in run["steps"]]
    assert sorted(step_ids) == ["a", "b", "in", "merge", "out"]
    assert len(step_ids) == len(set(step_ids)), "a join node must execute exactly once"
    merge = next(step for step in run["steps"] if step["step_id"] == "merge")
    assert merge["output"]["count"] == 2


def test_condition_not_matching_skips_downstream(client):
    nodes = [
        {"id": "in", "type": "input", "depends_on": []},
        {"id": "gate", "type": "condition", "depends_on": ["in"], "config": {"source": "$input", "operator": "contains", "value": "zzz-not-in-task"}},
        {"id": "after", "type": "output", "depends_on": ["gate"]},
    ]
    workflow_id = _create(client, "Gated", nodes)
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    steps = {s["step_id"]: s for s in run["steps"]}

    assert steps["in"]["status"] == "completed"
    assert steps["gate"]["status"] == "completed"
    assert steps["gate"]["output"]["node_type"] == "condition"
    assert steps["gate"]["output"]["matched"] is False
    assert steps["after"]["status"] == "skipped"
    assert steps["after"]["type"] == "output"
    assert steps["after"]["output"]["skipped"] is True
    assert run["status"] == "completed", run


def test_condition_matching_executes_downstream(client):
    nodes = [
        {"id": "in", "type": "input", "depends_on": []},
        {"id": "gate", "type": "condition", "depends_on": ["in"], "config": {"source": "$input", "operator": "contains", "value": "forecast"}},
        {"id": "after", "type": "output", "depends_on": ["gate"]},
    ]
    workflow_id = _create(client, "Ungated", nodes)
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    steps = {s["step_id"]: s for s in run["steps"]}
    assert steps["gate"]["output"]["matched"] is True
    assert steps["after"]["status"] == "completed"
    assert run["status"] == "completed"


def test_knowledge_node_retrieves_uploaded_document(client):
    upload = client.post(
        "/api/documents",
        files={"file": ("zephyr-notes.txt", b"The zephyr protocol keeps 42 shards in the ledger.", "text/plain")},
    )
    assert upload.status_code == 200, upload.text

    nodes = [
        {"id": "kb", "type": "knowledge", "depends_on": [], "config": {"query": "zephyr shards", "top_k": 5}},
        {"id": "out", "type": "output", "depends_on": ["kb"]},
    ]
    workflow_id = _create(client, "Knowledge run", nodes)
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": "What does the zephyr protocol do?"})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    steps = {s["step_id"]: s for s in run["steps"]}
    assert run["status"] == "completed", run
    assert steps["kb"]["type"] == "knowledge"
    assert steps["kb"]["output"]["node_type"] == "knowledge"
    assert steps["kb"]["output"]["count"] >= 1, steps["kb"]["output"]
    assert any("zephyr" in str(item.get("snippet", "")).lower() for item in steps["kb"]["output"]["results"])
    assert "zephyr" in steps["kb"]["output"]["answer"].lower()
    assert "zephyr" in steps["out"]["answer"].lower()


def test_auditor_failure_marks_run_partial(client):
    nodes = [
        {"id": "in", "type": "input", "depends_on": []},
        {"id": "check", "type": "auditor", "depends_on": ["in"], "config": {"require_nonempty": True, "must_contain": "IMPOSSIBLE_TOKEN"}},
    ]
    workflow_id = _create(client, "Auditor gate", nodes)
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    steps = {s["step_id"]: s for s in run["steps"]}

    assert steps["in"]["status"] == "completed"
    assert steps["check"]["status"] == "failed"
    assert steps["check"]["type"] == "auditor"
    assert steps["check"]["output"]["passed"] is False
    failed_checks = [c for c in steps["check"]["output"]["checks"] if not c["passed"]]
    assert failed_checks and failed_checks[0]["check"] == "must_contain"
    assert run["status"] == "partial", run


def test_parallel_node_runs_operations_concurrently(client):
    nodes = [
        {
            "id": "par",
            "type": "parallel",
            "depends_on": [],
            "config": {
                "operations": [
                    {"tool_id": "open-meteo-forecast", "params": {"coordinates": {"latitude": 31.52, "longitude": 74.359}}},
                    {"tool_id": "nominatim-geocode", "params": {"location": "Lahore"}},
                ],
                "params": {},
            },
        },
        {"id": "out", "type": "output", "depends_on": ["par"]},
    ]
    workflow_id = _create(client, "Parallel run", nodes)
    ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": TASK})
    assert ran.status_code == 200, ran.text
    run = ran.json()["run"]
    steps = {s["step_id"]: s for s in run["steps"]}
    assert run["status"] == "completed", run
    assert steps["par"]["type"] == "parallel"
    assert steps["par"]["output"]["count"] == 2
    assert steps["par"]["input"]["executed_concurrently"] is True
    assert len(steps["par"]["output"]["results"]) == 2


# ------------------------------------------------------------ durable runs


def test_durable_run_uses_typed_executor(client):
    workflow_id = _create(client, "Durable typed", _weather_tool_nodes())
    started = client.post(f"/api/workflows/{workflow_id}/runs/durable", json={"input": TASK})
    assert started.status_code == 200, started.text
    run_id = started.json()["run"]["workflow_run_id"]

    deadline = time.time() + 20
    run: dict = {}
    while time.time() < deadline:
        response = client.get(f"/api/workflow-runs/{run_id}")
        assert response.status_code == 200, response.text
        run = response.json().get("run") or {}
        if run.get("status") in {"completed", "failed", "partial"}:
            break
        time.sleep(0.05)
    assert run.get("status") == "completed", run

    steps = run["result"]["steps"]
    assert [s["type"] for s in steps] == ["input", "tool", "output"]
    assert all("input" in s and "output" in s for s in steps)


def test_graph_workflow_can_be_deleted(client):
    workflow_id = _create(client, "Deletable graph", _weather_tool_nodes())
    deleted = client.delete(f"/api/workflows/{workflow_id}")
    assert deleted.status_code == 200, deleted.text
    listed = client.get("/api/workflows/graph").json()["workflows"]
    assert workflow_id not in {w["workflow_id"] for w in listed}


def test_resolve_reference_substitutes_embedded_refs():
    from app.workflow_nodes import resolve_reference

    outputs = {"n2": {"answer": "paper findings", "data": {"count": 7}}, "n3": {"answer": "sql findings"}}
    assert resolve_reference("$n2.answer", "task", outputs) == "paper findings"
    assert resolve_reference("Analyze: $n2.answer and $n3.answer", "task", outputs) == "Analyze: paper findings and sql findings"
    assert resolve_reference("$input", "raw task", outputs) == "raw task"
    assert resolve_reference("plain text, $5 each", "task", outputs) == "plain text, $5 each"
    with pytest.raises(ValueError, match="unavailable"):
        resolve_reference("Analyze: $n9.answer", "task", outputs)
