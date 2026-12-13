from __future__ import annotations

import asyncio

import pytest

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


def test_research_topic_stops_at_a_second_goal(services) -> None:
    goals, _ = asyncio.run(
        services.planner.decompose(
            "Research knowledge graph coordination and count the enrolled students."
        )
    )
    research = next(goal for goal in goals if goal.capability == "SearchResearchPapers")
    assert research.slots["query"] == "knowledge graph coordination"
    assert "count the enrolled" not in research.description


def test_definition_requests_extract_the_headword(services) -> None:
    cases = {
        "Define the word distributed": "distributed",
        "What does gravity mean?": "gravity",
        "Definition of machine learning": "machine learning",
        "Define the term entropy in simple terms": "entropy",
    }
    for task, expected in cases.items():
        goals, _ = asyncio.run(services.planner.decompose(task))
        definition = next(goal for goal in goals if goal.capability == "GetWordDefinition")
        assert definition.slots["word"] == expected, task


def test_wikipedia_requests_extract_the_topic_and_prefer_wikipedia(services) -> None:
    cases = {
        "Look up a Wikipedia summary of Pakistan": "Pakistan",
        "Wikipedia article about Ada Lovelace": "Ada Lovelace",
        "Tell me about the Eiffel Tower from Wikipedia": "the Eiffel Tower",
    }
    for task, expected in cases.items():
        goals, _ = asyncio.run(services.planner.decompose(task))
        reference = next(goal for goal in goals if goal.capability == "GetDBpediaSummary")
        assert reference.slots["title"] == expected, task
        assert reference.slots["prefer_tool"] == "wikipedia-summary", task


def test_multicurrency_crypto_comparison_plans_each_pair(services) -> None:
    goals, _ = asyncio.run(
        services.planner.decompose("Compare the price of Bitcoin in USD and EUR")
    )
    crypto = [goal for goal in goals if goal.capability == "GetCryptoPrice"]
    assert [(goal.slots["asset"], goal.slots["currency"]) for goal in crypto] == [
        ("bitcoin", "USD"),
        ("bitcoin", "EUR"),
    ]


def test_utility_requests_plan_real_tools(services) -> None:
    cases = {
        "Validate the email address dev@example.com": ("ValidateEmail", "email", "dev@example.com"),
        "Shorten the URL https://example.com/a/very/long/path": (
            "ShortenUrl",
            "url",
            "https://example.com/a/very/long/path",
        ),
        "Generate 3 UUIDs": ("GenerateUUID", "count", 3),
    }
    for task, (capability, slot, expected) in cases.items():
        goals, _ = asyncio.run(services.planner.decompose(task))
        goal = next(goal for goal in goals if goal.capability == capability)
        assert goal.slots[slot] == expected, task


def test_dictionary_fixture_never_answers_a_different_word(services) -> None:
    provider = services.providers.by_tool("dictionary-define")
    with pytest.raises(ValueError):
        asyncio.run(provider.offline({"word": "distributed"}))


def test_backup_mirrors_are_never_selected_as_primary_tools(services) -> None:
    mirror = services.graph.get("uuid-generate-backup")
    assert mirror is not None
    assert services.client._executable(mirror, services.client.ranking_policy()) is False


def test_mirror_execution_propagates_primary_failure(tmp_path) -> None:
    from app.config import Settings
    from app.providers.mirror import MirrorProvider
    from app.services import build_services

    live = build_services(
        Settings(offline_mode=False, runtime_dir=tmp_path / "runtime")
    )
    primary = live.providers.by_tool("data-transform")
    mirror_spec = live.graph.get("data-transform-backup")
    assert primary is not None and mirror_spec is not None
    mirror = MirrorProvider(primary, mirror_spec)
    with pytest.raises(ValueError):
        asyncio.run(mirror.execute({"data": "{not-json", "format": "json"}))


def test_multiline_transform_keeps_real_rows(services) -> None:
    task = "Transform data: name,value\nalpha,1\nbeta,2"
    goals, _ = asyncio.run(services.planner.decompose(task))
    transform = next(goal for goal in goals if goal.capability == "TransformData")
    assert transform.slots["data"] == "name,value\nalpha,1\nbeta,2"
    provider = services.providers.by_tool("data-transform")
    table = asyncio.run(provider.execute(transform.slots))
    assert table["table"]["row_count"] == 2
    assert table["table"]["columns"] == ["name", "value"]


def test_document_answer_prefers_fact_sentence_over_title(services) -> None:
    store = services.providers.document_store
    document = store.add_document(
        "research-brief-agentbazaar.txt",
        (
            b"AgentBazaar research brief\n\n"
            b"Ontology-governed agent discovery uses canonical capabilities, not keyword-only names.\n\n"
            b"The measured pilot improvement was 31 percent recall on alternative terminology.\n\n"
            b"Document evidence: the pilot deadline is 2026-12-20 and the review owner is the ontology team.\n"
        ),
        owner_user_id="user_document_test",
        owner_workspace_id="workspace_document_test",
    )
    provider = services.providers.by_tool("document-qa")
    assert provider is not None
    response = asyncio.run(
        provider.call(
            {
                "question": (
                    "According to the uploaded research brief, what is the pilot deadline "
                    "and the measured recall improvement?"
                ),
                "document_ids": [document.document_id],
            }
        )
    )
    assert response.status == "success", response.error
    answer = response.data["answer"]["answer"]
    assert "2026-12-20" in answer, answer
    assert "31 percent" in answer, answer
    assert answer.strip() != "AgentBazaar research brief"


def test_offline_definition_answer_discloses_fixture_source(services) -> None:
    result = asyncio.run(services.client.run("Define the word bazaar"))
    assert "A market in a Middle Eastern or Asian country." in result.answer
    assert "Source disclosure" in result.answer
    assert "fixture" in result.answer.lower()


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
    if result["status"] == "completed":
        assert result["handoffs"]
        assert all(
            handoff["kind"] != "error" and handoff["status"] in {"completed", "success"}
            for handoff in result["handoffs"]
        ), result["handoffs"]
    assert result["messages"]
    assert api.get(f"/api/tasks/{result['task_id']}").status_code == 200
    messages = api.get(f"/api/tasks/{result['task_id']}/messages")
    assert messages.status_code == 200
    assert messages.json()["messages"]
