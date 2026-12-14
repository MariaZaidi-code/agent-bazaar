"""LangGraph execution engine (integration B).

Proves what LangGraph concretely adds to ``POST /api/workflows/{id}/runs``:
concurrent independent branches, failure-stop routing, per-superstep streaming
events into the real ``ExecutionEventHub`` and stable topological step order.

The scheduling tests stub ONLY ``app.workflow_langgraph.execute_node`` (the
shared executor itself is covered end-to-end by ``test_workflow_nodes.py``);
the API test runs the real executor and the real event hub.
"""
from __future__ import annotations

import asyncio
import time
from typing import Any

import pytest

from app.config import Settings
from app.main import create_app
from app.services import build_services
from app.workflow_langgraph import run_workflow_graph
from tests.conftest import BrowserTestClient, register_workspace_user


class _Recorder:
    """Stand-in for execute_node: records calls/intervals, honours failures."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.intervals: dict[str, tuple[float, float]] = {}
        self.fail: set[str] = set()
        self.sleeps: dict[str, float] = {}
        self.sleep = 0.15

    async def __call__(
        self,
        state: Any,
        node: dict[str, Any],
        task: str,
        outputs: dict[str, Any],
        *,
        workspace_id: str,
        user_id: str,
    ) -> dict[str, Any]:
        node_id = str(node["id"])
        node_type = str(node.get("type") or "agent")
        self.calls.append(node_id)
        t0 = time.perf_counter()
        await asyncio.sleep(self.sleeps.get(node_id, self.sleep))
        self.intervals[node_id] = (t0, time.perf_counter())
        if node_id in self.fail:
            return {
                "step_id": node_id,
                "type": node_type,
                "agent": node_id,
                "status": "failed",
                "answer": "",
                "error": "boom",
                "input": {},
                "output": {},
                "duration_ms": 1,
                "task_id": "",
            }
        return {
            "step_id": node_id,
            "type": node_type,
            "agent": node_id,
            "status": "completed",
            "answer": "ok",
            "error": "",
            "input": {},
            "output": {"node_type": node_type, "answer": "ok"},
            "duration_ms": 1,
            "task_id": "",
        }


class _Hub:
    def __init__(self) -> None:
        self.published: list[dict[str, Any]] = []

    def publish(self, workspace_id: str, event_type: str, **fields: Any) -> dict[str, Any]:
        event = {"workspace_id": workspace_id, "type": event_type, **fields}
        self.published.append(event)
        return event


@pytest.fixture()
def engine(monkeypatch):
    import app.workflow_langgraph as module

    recorder = _Recorder()
    monkeypatch.setattr(module, "execute_node", recorder)
    return recorder


def _chain() -> list[dict[str, Any]]:
    return [
        {"id": "a", "type": "input", "depends_on": []},
        {"id": "b", "type": "output", "depends_on": ["a"]},
    ]


# ------------------------------------------------------------------ engine


async def test_independent_branches_execute_concurrently(engine):
    nodes = [
        {"id": "a", "type": "input", "depends_on": []},
        {"id": "b", "type": "input", "depends_on": []},
        {"id": "join", "type": "merge", "depends_on": ["a", "b"]},
    ]
    started = time.perf_counter()
    steps, outputs, status = await run_workflow_graph(
        None, ordered=nodes, task="t", outputs={}, workspace_id="ws", user_id="u"
    )
    wall = time.perf_counter() - started

    assert status == "completed"
    assert set(outputs) == {"a", "b", "join"}
    # Roots overlap inside one superstep; the sequential loop would take
    # at least three sleeps (0.45s), the concurrent engine two (0.30s).
    a_start, a_end = engine.intervals["a"]
    b_start, b_end = engine.intervals["b"]
    assert min(a_end, b_end) >= max(a_start, b_start), "roots did not overlap"
    assert wall < engine.sleep * 2.75, f"wall {wall:.3f}s not concurrent"


async def test_failure_stops_downstream_but_not_parallel_siblings(engine):
    engine.fail = {"a"}
    nodes = [
        {"id": "a", "type": "input", "depends_on": []},
        {"id": "b", "type": "output", "depends_on": ["a"]},
        {"id": "c", "type": "input", "depends_on": []},
    ]
    steps, outputs, status = await run_workflow_graph(
        None, ordered=nodes, task="t", outputs={}, workspace_id="ws", user_id="u"
    )

    assert "b" not in engine.calls, "node downstream of a failure must never run"
    assert status == "partial", "sibling c completed before the failure"
    assert "a" not in outputs and "b" not in outputs
    assert set(outputs) == {"c"}
    # Downstream of the failure is persisted as an explicit blocked record
    # naming its failed dependency, never silently absent.
    assert [step["step_id"] for step in steps] == ["a", "b", "c"]
    blocked = next(step for step in steps if step["step_id"] == "b")
    assert blocked["status"] == "blocked"
    assert "a" in blocked["error"]


async def test_failure_with_no_completed_steps_is_failed(engine):
    engine.fail = {"a"}
    steps, outputs, status = await run_workflow_graph(
        None, ordered=_chain(), task="t", outputs={}, workspace_id="ws", user_id="u"
    )
    assert status == "failed"
    assert outputs == {}
    assert [step["step_id"] for step in steps] == ["a", "b"]
    assert steps[1]["status"] == "blocked"
    assert "a" in steps[1]["error"]
    assert engine.calls == ["a"], "b must not run after a failed"


async def test_superstep_updates_stream_workflow_step_events(engine):
    hub = _Hub()
    nodes = [
        {"id": "a", "type": "input", "depends_on": []},
        {"id": "b", "type": "input", "depends_on": []},
        {"id": "join", "type": "merge", "depends_on": ["a", "b"]},
    ]
    await run_workflow_graph(
        None,
        ordered=nodes,
        task="t",
        outputs={},
        workspace_id="ws-1",
        user_id="u",
        events=hub,
        run_id="run-42",
    )
    assert [event["type"] for event in hub.published] == ["workflow_step"] * 6
    assert {event["node_id"] for event in hub.published} == {"a", "b", "join"}
    for event in hub.published:
        assert event["kind"] == "WorkflowStep"
        assert event["run_id"] == "run-42"
        assert event["workspace_id"] == "ws-1"
    for node_id in {"a", "b", "join"}:
        assert {
            event["status"] for event in hub.published if event["node_id"] == node_id
        } == {"running", "completed"}


async def test_steps_persist_in_topological_order_despite_completion_order(engine):
    # a finishes last but is first topologically — persisted order must not
    # depend on which concurrent branch finished first.
    engine.sleeps = {"a": 0.2, "b": 0.01}
    nodes = [
        {"id": "a", "type": "input", "depends_on": []},
        {"id": "b", "type": "input", "depends_on": []},
        {"id": "join", "type": "merge", "depends_on": ["a", "b"]},
    ]
    steps, _, status = await run_workflow_graph(
        None, ordered=nodes, task="t", outputs={}, workspace_id="ws", user_id="u"
    )
    assert status == "completed"
    assert [step["step_id"] for step in steps] == ["a", "b", "join"]
    assert engine.intervals["b"][1] <= engine.intervals["a"][1], "b should finish first"


async def test_empty_graph_returns_completed(engine):
    steps, outputs, status = await run_workflow_graph(
        None, ordered=[], task="t", outputs={"seed": 1}, workspace_id="ws", user_id="u"
    )
    assert (steps, outputs, status) == ([], {"seed": 1}, "completed")
    assert engine.calls == []


# ------------------------------------------------------------- API end-to-end


def test_run_publishes_workflow_step_events_to_execution_hub(tmp_path):
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    app = create_app(settings)
    app.state.services = build_services(settings)
    with BrowserTestClient(app) as client:
        registered = register_workspace_user(client, email="lg-events@test.example")
        workspace_id = registered["workspace"]["workspace_id"]

        created = client.post(
            "/api/workflows/graph",
            json={
                "name": "LG streaming",
                "graph": {
                    "nodes": [
                        {"id": "in", "type": "input", "depends_on": []},
                        {"id": "out", "type": "output", "depends_on": ["in"]},
                    ]
                },
            },
        )
        assert created.status_code == 200, created.text
        workflow_id = created.json()["workflow"]["workflow_id"]

        ran = client.post(f"/api/workflows/{workflow_id}/runs", json={"input": "hello langgraph"})
        assert ran.status_code == 200, ran.text
        body = ran.json()["run"]
        assert body["status"] == "completed"
        assert [step["step_id"] for step in body["steps"]] == ["in", "out"]

        events = app.state.services.events.replay(workspace_id, 0)
        step_events = [event for event in events if event["type"] == "workflow_step"]
        assert {event["node_id"] for event in step_events} == {"in", "out"}
        assert {event["status"] for event in step_events} == {"running", "completed"}
        for node_id in {"in", "out"}:
            assert {
                event["status"] for event in step_events if event["node_id"] == node_id
            } == {"running", "completed"}
        assert {event["run_id"] for event in step_events} == {body["workflow_run_id"]}
