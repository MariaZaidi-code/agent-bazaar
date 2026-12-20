"""Request-to-answer lifecycle tests for open-ended questions and follow-ups.

These tests exercise the real ClientAgent pipeline with the offline tool
fixtures. The language-model path uses a stubbed LLMClient.complete so the
wiring, provenance and validation are tested without any network call.
"""

from __future__ import annotations

import asyncio

from app.agents import direct
from app.core.llm import LLMClient, LLMResult
from app.providers.base import ProviderResponse


def _run(services, task: str, **kwargs):
    return asyncio.run(services.client.run(task, **kwargs))


def test_classifier_routes_open_questions_and_leaves_actions_alone() -> None:
    comparison = direct.classify_direct_request(
        "What is the difference between supervised and unsupervised learning?"
    )
    assert comparison is not None and comparison.kind == "comparison"
    assert comparison.topics == ["supervised learning", "unsupervised learning"]

    definition = direct.classify_direct_request("What is a vector database?")
    assert definition is not None and definition.kind == "definition"
    assert definition.topics == ["vector database"]

    # Action / creative requests stay on the tool planner path.
    assert direct.classify_direct_request("Write a haiku about the ocean") is None
    assert direct.classify_direct_request("Plan a 3-day trip to Lahore") is None


def test_simple_question_uses_configured_llm_directly(services, monkeypatch) -> None:
    async def fake_complete(self, prompt, system=None, **kwargs):
        if "direct answer" not in (system or "").lower():
            # The optional LLM planner is tried first; it returns no plan here.
            return LLMResult(error="stub: no plan")
        return LLMResult(
            text=(
                "Supervised learning trains on labelled examples. "
                "Unsupervised learning finds structure in unlabelled data."
            ),
            tokens=40,
        )

    monkeypatch.setattr(LLMClient, "enabled", property(lambda self: True))
    monkeypatch.setattr(LLMClient, "complete", fake_complete)

    result = _run(services, "What is the difference between supervised and unsupervised learning?")
    assert result.status.value == "completed", result.answer
    assert "labelled examples" in result.answer
    assert "no external tool was called" in result.answer.lower()
    # No tool orchestration for a simple direct question.
    assert result.plan is None
    event_types = [event.event_type for event in result.trace]
    assert "request_understood" in event_types
    assert "direct_answer_started" in event_types
    assert "direct_answer_generated" in event_types
    assert "task_completed" in event_types


def test_simple_question_grounded_in_real_wikipedia_lookup_without_llm(services, monkeypatch) -> None:
    extracts = {
        "Supervised learning": (
            "Supervised learning is a paradigm in machine learning where input objects and a desired "
            "output value are used to train a model to predict the output of new input objects."
        ),
        "Unsupervised learning": (
            "Unsupervised learning is a method in machine learning that learns patterns from "
            "unlabelled data without a supervisor."
        ),
    }

    async def fake_call(self, params, correlation_id=""):
        title = str(params.get("title") or "")
        return ProviderResponse(
            status="success",
            data={
                "article": {
                    "title": title,
                    "extract": extracts[title],
                    "url": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"),
                }
            },
            source="live",
            schema_valid=True,
            latency_ms=1.0,
        )

    monkeypatch.setattr(type(services.providers.by_tool("wikipedia-summary")), "call", fake_call)

    result = _run(services, "What is the difference between supervised and unsupervised learning?")
    assert result.status.value == "completed", result.answer
    assert "Supervised learning is a paradigm" in result.answer
    assert "Unsupervised learning is a method" in result.answer
    assert "https://en.wikipedia.org/wiki/Supervised_learning" in result.answer
    assert result.plan is None
    event_types = [event.event_type for event in result.trace]
    assert "knowledge_evidence_retrieved" in event_types
    assert "task_completed" in event_types


def test_open_question_without_llm_or_evidence_does_not_invent(services) -> None:
    result = _run(services, "What is quantum entanglement?")
    assert result.status.value == "failed", result.answer
    answer = result.answer.lower()
    assert "will not guess" in answer
    assert "language model" in answer
    assert "nothing was run" in answer
    assert result.plan is None


def test_follow_up_reuses_previous_execution_context(services) -> None:
    first = _run(services, "Translate 'hello' to Urdu")
    assert first.status.value == "completed", first.answer
    second = _run(services, "Summarize the previous answer", follow_up_result=first)
    assert second.status.value == "completed", second.answer
    assert first.task_id in second.answer
    assert second.plan is None
    assert any("Follow-up synthesized from persisted execution" in warning for warning in second.warnings)


def _enable_stub_llm(monkeypatch) -> None:
    synthesis_text = (
        "## Executive summary\n"
        "Two specialists returned evidence for the request: the research specialist found relevant papers "
        "and the API integration specialist found matching open-source repositories. "
        "Read both sections together before choosing a project to evaluate further.\n\n"
        "## Relevant external research\nThe research specialist returned paper results.\n\n"
        "## Sources and citations\nSpecialist outputs are cited above.\n"
    )

    async def fake_complete(self, prompt, system=None, **kwargs):
        if "direct answer" in (system or "").lower():
            return LLMResult(text="A direct answer.", tokens=5)
        if "exactly these headings" in (system or "").lower():
            return LLMResult(text=synthesis_text, tokens=50)
        return LLMResult(error="stub: no plan")

    monkeypatch.setattr(LLMClient, "enabled", property(lambda self: True))
    monkeypatch.setattr(LLMClient, "complete", fake_complete)


def test_multi_domain_request_routes_through_broker_specialists(services, monkeypatch) -> None:
    _enable_stub_llm(monkeypatch)
    task = "Find research papers about vector databases and open source GitHub repositories for them"
    result = _run(services, task)
    assert result.status.value == "completed", result.answer
    # Routed through specialists, not composed as one Client tool chain.
    assert result.plan is None
    events = list(result.trace)
    routing = [event for event in events if event.event_type == "multi_agent_routing_started"]
    assert routing, [event.event_type for event in events]
    assignments = routing[0].data["assignments"]
    assert {item["recipient"] for item in assignments} == {"research-agent", "api-integration-agent"}
    assert sum(1 for event in events if event.event_type == "task_assigned") == 2
    assert sum(1 for event in events if event.event_type == "handoff_completed") == 2
    assert any(event.event_type == "multi_agent_routing_completed" for event in events)
    # Real specialist answers are combined by the existing synthesis builder (LLM mode here).
    assert any("synthesized over 2 specialist handoff(s) (llm)" in warning for warning in result.warnings)
    # Broker A2A messages are persisted with the task.
    messages = services.traces.messages(result.task_id)
    senders = {str(item.get("sender")) for item in messages}
    recipients = {str(item.get("recipient")) for item in messages}
    assert "research-agent" in senders | recipients
    assert "api-integration-agent" in senders | recipients


def test_multi_domain_request_routes_without_any_llm(services) -> None:
    # No language model is configured for these offline services.
    assert services.planner.llm.enabled is False
    task = "Find research papers about vector databases and open source GitHub repositories for them"
    result = _run(services, task)
    assert result.status.value == "completed", result.answer
    assert result.plan is None
    events = list(result.trace)
    routing = [event for event in events if event.event_type == "multi_agent_routing_started"]
    assert routing, [event.event_type for event in events]
    assert {item["recipient"] for item in routing[0].data["assignments"]} == {
        "research-agent",
        "api-integration-agent",
    }
    assert sum(1 for event in events if event.event_type == "handoff_completed") == 2
    # Without an LLM the existing deterministic synthesis still produces the answer.
    assert any("evidence-composer" in warning for warning in result.warnings)
    assert "**Executive summary**" in result.answer
    messages = services.traces.messages(result.task_id)
    assert any(str(item.get("sender")) == "research-agent" for item in messages)
    assert any(str(item.get("sender")) == "api-integration-agent" for item in messages)


def test_single_domain_request_stays_on_the_single_chain(services, monkeypatch) -> None:
    _enable_stub_llm(monkeypatch)
    result = _run(services, "Find research papers about multi-agent systems")
    assert result.status.value == "completed", result.answer
    assert result.plan is not None and result.plan.valid
    assert not any(event.event_type == "multi_agent_routing_started" for event in result.trace)


def test_provider_failure_is_not_reported_as_success(services) -> None:
    first = _run(services, "Tell me a joke about pirates")
    assert first.status.value == "completed", first.answer
    tool_id = first.plan.steps[0].tool_id
    provider = services.providers.by_tool(tool_id)
    assert provider is not None
    services.settings.use_substitution = False
    provider.fail_next = 1
    result = _run(services, "Tell me another joke about pirates")
    assert result.status.value == "failed", result.answer
    step = result.plan.steps[0]
    assert step.status.value == "failed"
    assert "Injected provider outage" in (step.error or "")
    assert "failed" in result.answer.lower()
    assert result.error
    # The failure is recorded in the trace; no success is fabricated.
    assert any(event.event_type == "step_failed" for event in result.trace)
