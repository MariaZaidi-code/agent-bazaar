"""Capability marketplace match endpoint + real AgentRegistry operations."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.a2a.messages import A2ATask
from tests.conftest import register_workspace_user


def test_match_endpoint_returns_ranked_reasons(api: TestClient) -> None:
    response = api.get("/api/marketplace/match", params={"capability": "GetWeatherForecast"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["capability"] == "GetWeatherForecast"
    assert body["count"] >= 1
    matches = body["matches"]
    scores = [m["score"] for m in matches]
    assert scores == sorted(scores, reverse=True)
    for match in matches:
        assert match["reasons"], match
        assert 0.0 <= match["trust"] <= 1.0


def test_match_endpoint_filters(api: TestClient) -> None:
    high = api.get("/api/marketplace/match", params={"capability": "GetWeatherForecast", "min_trust": 0.5})
    assert high.status_code == 200
    for match in high.json()["matches"]:
        assert match["trust"] >= 0.5
    # min_trust is bounded to [0, 1] by the endpoint contract.
    invalid = api.get("/api/marketplace/match", params={"capability": "GetWeatherForecast", "min_trust": 2.0})
    assert invalid.status_code == 422
    evidenced = api.get(
        "/api/marketplace/match",
        params={"capability": "GetWeatherForecast", "require_evidence": "true"},
    )
    assert evidenced.json()["count"] >= 1
    for match in evidenced.json()["matches"]:
        assert match["evidence"], match


def test_match_endpoint_resolves_capability_from_query(api: TestClient) -> None:
    response = api.get("/api/marketplace/match", params={"q": "weather forecast tomorrow"})
    assert response.status_code == 200
    assert response.json()["capability"] == "GetWeatherForecast"


def test_registry_operations_are_real(api: TestClient) -> None:
    register_workspace_user(api, "ops@test.example")
    registry = api.app.state.services.agents
    assert registry is not None
    names = {a["name"] for a in registry.agents()}
    assert names == {
        "planner",
        "retriever",
        "verifier",
        "executor",
        "synthesizer",
        "repair",
        "trust",
        "drift",
        # Named specialists exposed for real A2A routing.
        "research-agent",
        "data-analyst-agent",
        "api-integration-agent",
        "document-intelligence-agent",
        "code-agent",
    }

    planned = registry.run("planner", {"task": "What is the weather in Lahore tomorrow?"})
    subgoals = planned["result"]["subgoals"]
    assert subgoals, planned
    assert subgoals[0]["capability"]

    retrieved = registry.run("retriever", {"query": "weather forecast", "limit": 3})
    assert retrieved["result"]["tools"]

    verified = registry.run("verifier", {"tool_id": "open-meteo-forecast"})
    assert "verification" in verified["result"]

    executed = registry.run("executor", {"task": "What is the weather in Lahore tomorrow?"})
    assert executed["result"]["mode"] == "executed"
    assert executed["result"]["result"]["status"] == "completed"

    synthesized = registry.run("synthesizer", {"results": ["alpha", "beta", "alpha"]})
    assert synthesized["result"] == {"answer": "alpha\n\nbeta", "sources": 2}

    repaired = registry.run("repair", {"task": "weather in Lahore", "error": "boom"})
    assert repaired["result"]["strategy"] == "replan"
    assert repaired["result"]["candidates"]

    trust = registry.run("trust", {"provider_id": "open-meteo"})
    assert "score" in trust["result"]["trust"]

    drift = registry.run("drift", {})
    assert "alerts" in drift["result"]


def test_broker_routes_by_capability(api: TestClient) -> None:
    register_workspace_user(api, "ops-broker@test.example")
    broker = api.app.state.services.broker
    assert broker is not None
    message = broker.route(
        A2ATask(
            capability="synthesize",
            sender="test",
            payload={"results": ["one", "two"]},
        )
    )
    assert message.kind == "result"
    assert message.payload["result"]["answer"] == "one\n\ntwo"
