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


def test_sales_dataset_answers_match_independent_sqlite_calculation(services) -> None:
    import sqlite3

    provider = services.providers.by_tool("university-sql")
    assert provider is not None
    connection = sqlite3.connect(f"file:{services.settings.sample_sales_db}?mode=ro", uri=True)
    try:
        expected_count, expected_revenue = connection.execute(
            "SELECT COUNT(*), ROUND(SUM(revenue), 2) FROM sales"
        ).fetchone()
        monthly = connection.execute(
            "SELECT month, SUM(revenue) FROM sales GROUP BY month ORDER BY month"
        ).fetchall()
        products = connection.execute(
            "SELECT product, SUM(revenue) FROM sales GROUP BY product ORDER BY SUM(revenue) DESC"
        ).fetchall()
    finally:
        connection.close()

    totals = asyncio.run(provider.execute({"question": "Analyze this sales dataset: total sales and record count"}))
    assert totals["table"]["rows"][0]["records"] == expected_count
    assert totals["table"]["rows"][0]["total_revenue"] == expected_revenue

    monthly_rows = asyncio.run(provider.execute({"question": "Show the monthly sales trend for the sales dataset"}))[
        "table"
    ]["rows"]
    assert [(row["month"], row["total_revenue"]) for row in monthly_rows] == monthly

    product_rows = asyncio.run(
        provider.execute({"question": "Which product has the highest sales in the sales dataset?"})
    )["table"]["rows"]
    assert [(row["product"], row["total_revenue"]) for row in product_rows] == products

    combined = asyncio.run(
        services.client.run(
            "Analyze this sales dataset. Tell me the total number of records, total sales, "
            "average sales, highest-selling product, lowest-selling product, and monthly "
            "sales trend. Explain the most important findings."
        )
    )
    assert combined.status.value == "completed", combined.answer
    assert f"Records: {expected_count}" in combined.answer
    assert f"Total sales (revenue): {expected_revenue:.2f}" in combined.answer
    assert products[0][0] in combined.answer and products[-1][0] in combined.answer
    assert "Monthly sales trend" in combined.answer
    assert monthly[0][0] in combined.answer and monthly[-1][0] in combined.answer


def test_quarter_comparison_uses_real_quarter_rows_and_plain_language(services) -> None:
    import sqlite3

    connection = sqlite3.connect(f"file:{services.settings.sample_sales_db}?mode=ro", uri=True)
    try:
        quarters = dict(
            connection.execute(
                "SELECT CASE WHEN month BETWEEN '2026-01' AND '2026-03' "
                "THEN 'Q1 2026' ELSE 'Q2 2026' END, SUM(revenue) "
                "FROM sales GROUP BY 1"
            ).fetchall()
        )
    finally:
        connection.close()
    q1_revenue = float(quarters["Q1 2026"])
    q2_revenue = float(quarters["Q2 2026"])

    provider = services.providers.by_tool("university-sql")
    assert provider is not None
    result = asyncio.run(
        provider.execute(
            {
                "question": "Compare Q1 and Q2 2026 revenue using specialist agents "
                "and report the differences with evidence"
            }
        )
    )
    by_period = {row["period"]: row for row in result["table"]["rows"]}
    assert float(by_period["Q1 2026"]["total_revenue"]) == q1_revenue
    assert float(by_period["Q2 2026"]["total_revenue"]) == q2_revenue

    combined = asyncio.run(
        services.client.run(
            "Compare Q1 and Q2 2026 revenue using your specialist agents and report the differences with evidence"
        )
    )
    assert combined.status.value == "completed", combined.answer
    assert f"Q1 2026 revenue was {q1_revenue:,.2f}" in combined.answer
    assert f"Q2 2026 revenue was {q2_revenue:,.2f}" in combined.answer
    assert f"grew by {(q2_revenue - q1_revenue):,.2f}" in combined.answer
    # One plain-language comparison, not the raw result repeated per step.
    assert combined.answer.count("Q2 2026 revenue was") == 1
    assert "SELECT" not in combined.answer


def test_followup_summarize_uses_persisted_previous_execution(services) -> None:
    previous = asyncio.run(services.client.run("What is the weather forecast for Lahore tomorrow?"))
    assert previous.status.value == "completed", previous.answer
    follow = asyncio.run(
        services.client.run("Summarize that result", follow_up_result=previous)
    )
    assert follow.status.value == "completed"
    assert "Based on the previous execution" in follow.answer
    assert previous.task_id in follow.answer
    assert any("persisted execution" in warning for warning in follow.warnings)


def test_github_synthesis_includes_urls_and_recommendation(services) -> None:
    result = asyncio.run(
        services.client.run(
            "Search GitHub for repositories related to agent orchestration. Recommend the best one."
        )
    )
    assert result.status.value == "completed", result.answer
    assert "github.com" in result.answer
    assert "Recommendation:" in result.answer


def test_compare_two_research_topics_plans_two_goals(services) -> None:
    goals, _ = asyncio.run(
        services.planner.decompose(
            "Compare the results of two research topics: solar energy storage and wind turbine efficiency."
        )
    )
    papers = [goal for goal in goals if goal.capability == "SearchResearchPapers"]
    assert [goal.slots["query"] for goal in papers] == [
        "solar energy storage",
        "wind turbine efficiency",
    ]
    result = asyncio.run(
        services.client.run(
            "Compare the results of two research topics: solar energy storage and wind turbine efficiency."
        )
    )
    assert result.status.value == "completed", result.answer
    assert result.plan is not None
    assert [step.capability for step in result.plan.steps].count("SearchResearchPapers") == 2


def test_transform_csv_dedupes_when_data_supplied(services) -> None:
    prompt = "Transform this CSV by removing duplicate rows: name,value\nalpha,1\nbeta,2\nalpha,1"
    goals, _ = asyncio.run(services.planner.decompose(prompt))
    goal = next(goal for goal in goals if goal.capability == "TransformData")
    assert goal.slots.get("dedupe") is True
    provider = services.providers.by_tool("data-transform")
    table = asyncio.run(provider.execute(goal.slots))
    assert table["table"]["row_count"] == 2
    result = asyncio.run(services.client.run(prompt))
    assert result.status.value == "completed", result.answer


def test_transform_without_data_fails_with_missing_information(services) -> None:
    result = asyncio.run(services.client.run("Transform this CSV by removing duplicate rows."))
    assert result.status.value == "failed"
    assert "couldn't execute" in result.answer.lower()
    assert "Missing information" in result.answer


def test_unrelated_request_fails_honestly_with_recovery_path(services) -> None:
    """A request no capability covers must fail honestly with a usable recovery path,
    never presenting an unrelated capability as an executed plan."""
    result = asyncio.run(services.client.run("Write a haiku about the ocean"))
    assert result.status.value == "failed", result.answer
    answer = result.answer.lower()
    assert "couldn't execute" in answer
    assert "nothing was run" in answer
    assert "not proof" in answer or "not an executable plan" in answer
    assert "recovery" in answer
    assert "agent marketplace" in answer
    # candidates are disclosed as suggestions, never as executed work
    assert "not executed" in answer or "not executed and likely not" in answer


def test_joke_request_executes_registered_keyless_tool(services) -> None:
    """A joke intent must route to the registered GetQuote tool (joke-random,
    keyless, no required inputs) and execute it for real — not fail discovery."""
    result = asyncio.run(services.client.run("Tell me a joke about pirates"))
    assert result.status.value == "completed", result.answer
    assert result.answer and len(result.answer.strip()) > 20
    assert result.plan.valid and result.plan.steps
    assert result.plan.steps[0].capability == "GetQuote"


def test_retriever_ranks_document_tool_for_document_query(services) -> None:
    hits = services.retriever.search(
        "Find an agent that can retrieve information from documents and another agent that can analyze structured data",
        top_k=8,
    )
    tool_ids = [tool.id for tool, _score, _reasons in hits]
    assert "document-qa" in tool_ids, tool_ids


def test_github_repository_for_subject_extraction(services) -> None:
    goals, _ = asyncio.run(
        services.planner.decompose("Find information about a GitHub repository for agent orchestration.")
    )
    repos = next(goal for goal in goals if goal.capability == "SearchRepositories")
    assert repos.slots["query"] == "agent orchestration"


def test_uuid_provider_never_replays_cached_values(services) -> None:
    provider = services.providers.by_tool("uuid-generate")
    assert provider is not None
    assert provider.cache_enabled is False
    first = asyncio.run(provider.execute({}))
    second = asyncio.run(provider.execute({}))
    assert first["uuids"] != second["uuids"]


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


def test_xlsx_upload_extracts_cell_text_not_binary(services) -> None:
    import io
    import zipfile

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "xl/sharedStrings.xml",
            '<?xml version="1.0"?><sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            "<si><t>region</t></si><si><t>units</t></si><si><t>revenue</t></si>"
            "<si><t>North</t></si><si><t>South</t></si></sst>",
        )
        archive.writestr(
            "xl/worksheets/sheet1.xml",
            '<?xml version="1.0"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
            '<row r="1"><c r="A1" t="s"><v>0</v></c><c r="B1" t="s"><v>1</v></c><c r="C1" t="s"><v>2</v></c></row>'
            '<row r="2"><c r="A2" t="s"><v>3</v></c><c r="B2"><v>120</v></c><c r="C2"><v>18400</v></c></row>'
            '<row r="3"><c r="A3" t="s"><v>4</v></c><c r="B3"><v>95</v></c><c r="C3"><v>13900</v></c></row>'
            "</sheetData></worksheet>",
        )
    store = services.providers.document_store
    document = store.add_document(
        "sales.xlsx",
        buffer.getvalue(),
        owner_user_id="user_xlsx_test",
        owner_workspace_id="workspace_xlsx_test",
    )
    chunks = store.get_chunks(document.document_id)
    joined = "\n".join(chunk["text"] for chunk in chunks)
    assert "North" in joined and "18400" in joined
    assert "\x03\x04" not in joined  # no raw ZIP bytes indexed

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


def test_generic_research_request_asks_for_a_specific_topic(services) -> None:
    prompt = "Research technical topics and report findings with citations."
    assert services.planner.research_needs_topic(prompt) is True
    assert services.planner.deterministic_subgoals(prompt) == []
    result = asyncio.run(services.client.run(prompt))
    assert result.status.value == "failed", result.answer
    assert "specific technical topic" in result.answer
    trace_text = str([event.model_dump(mode="json") for event in result.trace])
    assert "arxiv-search" not in trace_text


def test_research_report_includes_findings_and_citations(services) -> None:
    result = asyncio.run(
        services.client.run(
            "Find recent research papers on vector databases and report findings with citations."
        )
    )
    assert result.status.value == "completed", result.answer
    assert "research results" in result.answer.lower()
    assert "findings and citations" in result.answer.lower()
    assert "Finding:" in result.answer
    assert "Citations:" in result.answer
    assert "vector databases" in result.answer
    assert "arxiv.org" in result.answer


def test_arxiv_multiword_query_is_quoted_as_a_phrase() -> None:
    from app.providers.arxiv_provider import _search_query

    assert _search_query("vector databases") == 'all:"vector databases"'
    assert _search_query("vector databases", quoted=False) == "all:vector databases"
    assert _search_query("GraphRAG") == "all:GraphRAG"


def test_dataset_analysis_prompts_plan_structured_data(services) -> None:
    prompts = [
        "Analyze the available sample business dataset. Tell me how many records it contains, "
        "show the most important numerical statistics, and identify any useful patterns.",
        "Count all records in the dataset, calculate the average of the main numerical column, "
        "identify the maximum and minimum, and summarize the result.",
        "Research a technology topic, analyze the relevant available structured data, "
        "and combine the findings into one report.",
    ]
    for prompt in prompts:
        goals, _ = asyncio.run(services.planner.decompose(prompt))
        assert any(goal.capability == "QueryStructuredData" for goal in goals), prompt


def test_dataset_analysis_task_reports_statistics_computed_from_rows(services) -> None:
    result = asyncio.run(
        services.client.run(
            "Analyze the available sample business dataset. Tell me how many records it "
            "contains, show the most important numerical statistics, and identify any useful patterns."
        )
    )
    assert result.status.value == "completed", result.answer
    assert "Statistics computed from the returned rows" in result.answer
    # Sample DB: 20 students across 4 programs (8/5/4/3) per ensure_sample_database.
    assert "total (sum across groups) 20" in result.answer
    assert "students min 3, max 8" in result.answer


def test_open_source_projects_prompts_plan_research_and_repositories(services) -> None:
    cases = {
        "Research the latest developments in open-source multi-agent AI frameworks. "
        "Identify three relevant projects, explain what each is used for, and compare their strengths.": (
            "open-source multi-agent AI frameworks"
        ),
        "Find three open-source projects related to multi-agent orchestration. "
        "Explain their main purpose and compare their approaches.": "multi-agent orchestration",
    }
    for prompt, subject in cases.items():
        goals, _ = asyncio.run(services.planner.decompose(prompt))
        by_capability = {goal.capability: goal for goal in goals}
        assert by_capability["SearchResearchPapers"].slots["query"] == subject, prompt
        assert by_capability["SearchRepositories"].slots["query"] == subject, prompt


def test_github_exact_prompt_extracts_subject_only(services) -> None:
    prompt = (
        "Search GitHub for repositories related to agent-to-agent communication. "
        "Return five relevant repositories with their descriptions and repository links."
    )
    goals, _ = asyncio.run(services.planner.decompose(prompt))
    repos = next(goal for goal in goals if goal.capability == "SearchRepositories")
    assert repos.slots["query"] == "agent-to-agent communication"

    prompt2 = (
        "Find five relevant repositories on GitHub for agent orchestration "
        "and explain what each project provides."
    )
    goals2, _ = asyncio.run(services.planner.decompose(prompt2))
    repos2 = next(goal for goal in goals2 if goal.capability == "SearchRepositories")
    assert repos2.slots["query"] == "agent orchestration"


def test_bounded_specialist_run_drops_out_of_scope_subgoals(services) -> None:
    # A research-only allowlist must execute the papers goal and skip the
    # repositories goal the planner also derived, instead of failing the
    # whole chain (coordinator specialists hit exactly this).
    result = asyncio.run(
        services.client.run(
            "Find three open-source projects related to multi-agent orchestration. "
            "Explain their main purpose and compare their approaches.",
            allowed_tool_ids=["crossref-works", "arxiv-search"],
        )
    )
    assert result.status.value == "completed", result.answer
    assert "research results" in result.answer.lower()


def test_document_scoped_unplannable_question_reaches_provider(services) -> None:
    store = services.providers.document_store
    document = store.add_document(
        "qa-phone-report.txt",
        b"Quarterly operations report\n\nThe pilot deadline is 2026-12-20 and the review owner is the ontology team.\n",
        owner_user_id="user_phone_test",
        owner_workspace_id="workspace_phone_test",
    )
    result = asyncio.run(
        services.client.run(
            "What is the author's phone number?",
            document_ids=[document.document_id],
            allowed_tool_ids=["document-qa"],
        )
    )
    assert result.status.value == "completed", result.answer
    assert "does not directly answer" in result.answer


def test_document_summary_question_returns_fact_sentences(services) -> None:
    store = services.providers.document_store
    document = store.add_document(
        "qa-summary-report.txt",
        (
            b"Quarterly operations report\n\n"
            b"The quarterly review recorded revenue growth of 18 percent compared with the previous quarter.\n\n"
            b"The pilot deadline for the ontology programme is 2026-12-20 and the review owner is the ontology team.\n\n"
            b"The federation path requires SHACL validation before promotion.\n"
        ),
        owner_user_id="user_summary_test",
        owner_workspace_id="workspace_summary_test",
    )
    provider = services.providers.by_tool("document-qa")
    assert provider is not None
    response = asyncio.run(
        provider.call(
            {
                "question": "Summarize this document, identify its main objectives, extract important dates and requirements, and list the key conclusions.",
                "document_ids": [document.document_id],
            }
        )
    )
    assert response.status == "success", response.error
    answer = response.data["answer"]["answer"]
    assert "18 percent" in answer, answer
    assert "2026-12-20" in answer, answer
    assert "does not directly answer" not in answer


def test_multi_part_research_and_document_task_keeps_both_branches(services) -> None:
    goals, _ = asyncio.run(
        services.planner.decompose(
            "Research the topic of multi-agent systems, retrieve relevant information "
            "from my uploaded document, and produce a combined report with separate "
            "research findings and document-based findings."
        )
    )
    capabilities = [goal.capability for goal in goals]
    assert "SearchResearchPapers" in capabilities
    assert "AnswerFromDocument" in capabilities


def test_unknown_dataset_column_fails_without_substituting_statistics(services) -> None:
    result = asyncio.run(
        services.client.run("What is the average revenue_wrong_column_xyz in the dataset?")
    )
    assert result.status.value == "failed"
    assert "revenue_wrong_column_xyz" in (result.answer + (result.error or ""))
    assert "Statistics computed" not in result.answer


def test_unknown_sales_column_fails_without_substituting_statistics(services) -> None:
    result = asyncio.run(
        services.client.run(
            "Analyze my sales database and show the average revenue_wrong_column_xyz by product"
        )
    )
    assert result.status.value == "failed"
    assert "revenue_wrong_column_xyz" in (result.answer + (result.error or ""))
    assert "Statistics computed" not in result.answer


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
