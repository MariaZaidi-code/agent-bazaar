from __future__ import annotations

import asyncio

from app.a2a import A2ATask, Broker
from app.agents.agent_registry import AgentSpec
from app.platform import PlatformStore
from app.providers.document_provider import DocumentStore


def test_document_planning_never_decomposes_to_quote(services) -> None:
    goals, _ = asyncio.run(
        services.planner.decompose(
            "Using the uploaded PDF, answer the question: What is the project deadline?",
        )
    )
    assert [goal.capability for goal in goals] == ["AnswerFromDocument"]


def test_real_decompositions_cover_non_weather_agents(services) -> None:
    cases = {
        "Find recent Hacker News about agent frameworks": "SearchNews",
        "Search GitHub repositories for async Python clients": "SearchRepositories",
        "Search Stack Overflow questions about FastAPI dependencies": "SearchQuestions",
        "Translate the sentence 'hello' from English to Urdu": "TranslateText",
        "Define the word distributed": "GetWordDefinition",
        "Look up a Wikipedia summary of Pakistan": "GetDBpediaSummary",
        "Generate a UUID": "GenerateUUID",
    }
    for task, capability in cases.items():
        goals, _ = asyncio.run(services.planner.decompose(task))
        assert capability in [goal.capability for goal in goals], task


def test_document_run_keeps_selected_scope_and_document_tool(services) -> None:
    result = asyncio.run(
        services.client.run(
            "Agent purpose: Document Intelligence\n\n"
            "Agent instructions: Answer only from selected knowledge sources.\n\n"
            "User request: What is the project deadline?",
            document_ids=["doc-selected"],
            allowed_tool_ids=["document-qa"],
        )
    )
    assert result.status in {"completed", "failed"}
    trace_text = str([event.model_dump(mode="json") for event in result.trace])
    assert "GetQuote" not in trace_text
    assert "AnswerFromDocument" in trace_text


def test_document_text_strips_utf8_bom() -> None:
    assert DocumentStore._extract_text("audit.txt", b"\xef\xbb\xbfAgent Bazaar") == "Agent Bazaar"


def test_authoritative_catalogue_contains_exact_new_agents(tmp_path) -> None:
    store = PlatformStore(tmp_path / "runtime" / "platform.db")
    names = {row["name"] for row in store.list_agents(public_only=True)}
    assert {
        "Research Agent",
        "Data Analyst Agent",
        "API Integration Agent",
        "Document Intelligence Agent",
        "Workflow Coordinator Agent",
    }.issubset(names)


def test_a2a_handoff_is_recorded_with_task_history() -> None:
    broker = Broker()
    broker.register_agent(
        AgentSpec(
            name="worker",
            capability="Research",
            description="returns a real handler result",
            handler=lambda payload: {"handled": payload["topic"]},
        )
    )
    task = A2ATask(
        id="handoff-task",
        sender="coordinator",
        recipient="worker",
        capability="Research",
        payload={"topic": "agent marketplaces"},
    )
    result = broker.route(task)
    history = broker.history(task.id)
    assert result.kind == "result"
    assert any(message.kind == "handoff" and message.recipient == "worker" for message in history)
    assert any(message.kind == "result" and message.task_id == task.id for message in history)


def test_coordinator_endpoint_handoff_payload_and_persistence(api) -> None:
    from tests.conftest import register_workspace_user

    register_workspace_user(api, "coordinator@example.test")
    response = api.post(
        "/api/coordinator/run",
        json={"task": "Search recent research papers on knowledge graphs"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["task_id"].startswith("coord_")
    assert result["status"] in {"completed", "failed"}
    assert isinstance(result["handoffs"], list)
    assert result["messages"]
    assert api.get(f"/api/tasks/{result['task_id']}").status_code == 200
    messages = api.get(f"/api/tasks/{result['task_id']}/messages")
    assert messages.status_code == 200
    assert messages.json()["messages"]
