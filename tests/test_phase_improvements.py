from __future__ import annotations

from app.agents.client import ClientAgent
from app.config import Settings
from app.services import build_services


def _planner(tmp_path):
    return build_services(Settings(offline_mode=True, runtime_dir=tmp_path / "runtime")).planner


def test_business_context_supplies_research_topic(tmp_path) -> None:
    planner = _planner(tmp_path)
    task = (
        "Find recent research papers about the topic and summarise the key findings. "
        "Business context: Find research papers about retrieval augmented generation and summarize the key findings."
    )
    goals = planner.deterministic_subgoals(task)
    assert [g.capability for g in goals] == ["SearchResearchPapers"]
    assert goals[0].slots["query"] == "retrieval augmented generation"


def test_combined_developer_request_uses_separate_queries(tmp_path) -> None:
    planner = _planner(tmp_path)
    goals = planner.deterministic_subgoals(
        "Find GitHub repositories for retrieval augmented generation and Stack Overflow questions about vector search."
    )
    by_cap = {g.capability: g.slots["query"] for g in goals}
    assert by_cap["SearchRepositories"] == "retrieval augmented generation"
    assert by_cap["SearchQuestions"] == "vector search"


def test_repos_recovered_from_persisted_answer_for_followup() -> None:
    answer = (
        "1. HKUDS/LightRAG (41236 stars), language Python — RAG engine — https://github.com/HKUDS/LightRAG\n"
        "Sources: https://github.com/microsoft/graphrag"
    )
    repos = ClientAgent._repos_from_answer(answer)
    names = [r["name"] for r in repos]
    assert "HKUDS/LightRAG" in names
    assert "microsoft/graphrag" in names
    assert any(r["stars"] > 0 for r in repos)
