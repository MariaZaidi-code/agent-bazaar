"""Ranked natural-language agent discovery: real evidence, no invented scores."""

from __future__ import annotations

from app.agents.agent_discovery import rank_agents, score_overall, score_query_fit
from tests.conftest import register_workspace_user

# --- query fit --------------------------------------------------------------


def test_query_fit_scores_real_fields() -> None:
    result = score_query_fit(
        "weather forecast",
        name="Local Weather Guide",
        summary="Gets a local forecast and explains it.",
        category="research",
        capabilities=["open-meteo-forecast"],
        service_texts=["Open Meteo Forecast return a weather forecast"],
    )
    assert result["query_fit"] > 0.5
    assert "weather" in result["matched_terms"] or "forecast" in result["matched_terms"]
    assert result["matched_fields"]
    fields = set(result["matched_fields"])
    assert "name" in fields


def test_stopwords_are_ignored_and_empty_query_is_neutral() -> None:
    assert score_query_fit("", name="anything")["query_fit"] == 0.0
    assert score_query_fit("please get me the", name="x")["query_fit"] == 0.0


def test_query_fit_is_capped_at_one() -> None:
    result = score_query_fit("weather", name="weather weather", summary="weather")
    assert result["query_fit"] == 1.0


# --- overall ----------------------------------------------------------------


def test_overall_is_honestly_marked_when_nothing_is_measured() -> None:
    empty = score_overall([{"score": 0.5, "calls": 0, "probes": 0, "schema_pass": 0}])
    assert empty["overall_score"] == 0.5
    assert empty["evidence_level"] == "none"
    assert empty["evidence"] == 0


def test_overall_uses_measured_trust() -> None:
    rows = [
        {"score": 0.9, "calls": 5, "probes": 3, "schema_pass": 4, "contradictions": 0},
        {"score": 0.7, "calls": 5, "probes": 3, "schema_pass": 4, "contradictions": 1},
    ]
    out = score_overall(rows)
    assert out["overall_score"] == 0.8
    assert out["evidence_level"] == "measured"
    assert out["evidence"] > 0
    assert out["contradictions"] == 1


def test_overall_scores_are_clamped() -> None:
    out = score_overall([{"score": 5, "calls": 1}, {"score": -2, "calls": 1}])
    assert out["overall_score"] == 0.5


# --- ranking ----------------------------------------------------------------


def _agent(name: str, summary: str, caps: list[str]) -> dict:
    return {
        "agent_id": name.lower().replace(" ", "_"),
        "name": name,
        "summary": summary,
        "category": "research",
        "version_status": "published",
        "version": 1,
        "capabilities": caps,
    }


def test_rank_orders_by_final_score_and_reports_evidence() -> None:
    weather_tool = {
        "id": "open-meteo-forecast",
        "name": "Open Meteo Forecast",
        "description": "Return a weather forecast for a place.",
        "capability": "WeatherForecast",
        "provider_id": "open-meteo",
    }
    tools = {"open-meteo-forecast": weather_tool}

    def tool_for(tool_id):
        return tools.get(tool_id)

    def trust_for(provider_id, capability=""):
        if provider_id == "open-meteo":
            return {"score": 0.9, "calls": 30, "probes": 10, "schema_pass": 25, "contradictions": 0}
        return {"score": 0.5, "calls": 0}

    agents = [
        _agent("Local Weather Guide", "Gets a local forecast and explains it.", ["open-meteo-forecast"]),
        _agent("Recipe Finder", "Finds recipes to cook at home.", []),
    ]
    ranked = rank_agents("weather forecast", agents, trust_for=trust_for, tool_for=tool_for, limit=10)
    assert ranked[0]["name"] == "Local Weather Guide"
    assert ranked[0]["query_fit"] > ranked[1]["query_fit"]
    assert ranked[0]["final_score"] == round(ranked[0]["query_fit"] * ranked[0]["overall_score"], 6)
    assert ranked[0]["overall_score"] == 0.9
    assert ranked[0]["evidence_level"] == "measured"
    assert ranked[0]["reasoning"]
    assert ranked[0]["dependencies"][0]["name"] == "Open Meteo Forecast"


def test_unavailable_capability_is_reported_not_fabricated() -> None:
    ranked = rank_agents(
        "weather",
        [_agent("Weather", "weather agent", ["missing-tool"])],
        trust_for=lambda provider_id, capability="": {},
        tool_for=lambda tool_id: None,
    )
    assert ranked[0]["dependencies"][0]["status"] == "unavailable"
    assert any("unavailable capability" in reason for reason in ranked[0]["reasoning"])


def test_no_query_term_match_scores_zero() -> None:
    ranked = rank_agents(
        "quantum astronomy",
        [_agent("Recipe Finder", "Finds recipes to cook at home.", [])],
        trust_for=lambda provider_id, capability="": {"score": 1.0, "calls": 99},
        tool_for=lambda tool_id: None,
    )
    assert ranked[0]["query_fit"] == 0.0
    assert ranked[0]["final_score"] == 0.0


# --- API --------------------------------------------------------------------


def _seed_weather_agent(api) -> None:
    created = api.post(
        "/api/agents",
        json={
            "name": "Local Weather Guide",
            "summary": "Gets a local forecast and explains it in plain language.",
            "instructions": "Use the forecast capability and summarize the useful details.",
            "category": "research",
            "visibility": "public",
            "capabilities": ["open-meteo-forecast", "nominatim-geocode"],
        },
    )
    assert created.status_code == 200, created.text
    agent_id = created.json()["agent"]["agent_id"]
    assert api.post(f"/api/agents/{agent_id}/publish").status_code == 200


def test_agent_search_endpoint_ranks_published_agents(api) -> None:
    register_workspace_user(api, "discover@example.test")
    _seed_weather_agent(api)
    response = api.get("/api/agent-search", params={"q": "check the weather forecast for a place", "limit": 5})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["count"] >= 1
    top = body["agents"][0]
    assert top["name"] == "Local Weather Guide"
    assert top["query_fit"] > 0
    assert top["final_score"] > 0
    assert top["evidence_level"] in {"none", "limited", "measured"}
    assert top["match_evidence"]["query_terms"]
    assert isinstance(top["reasoning"], list) and top["reasoning"]
    assert "owner_user_id" not in top
    assert "workspace_id" not in top
    # Steps/services come from real capability ids only.
    assert "open-meteo-forecast" in top["capabilities"]


def test_agent_search_is_guest_safe_for_published_agents(api) -> None:
    register_workspace_user(api, "seed@example.test")
    _seed_weather_agent(api)
    api.post("/api/auth/logout")
    response = api.get("/api/agent-search", params={"q": "weather"})
    assert response.status_code == 200
    names = [item["name"] for item in response.json()["agents"]]
    assert "Local Weather Guide" in names


def test_agent_search_never_invents_agents(api) -> None:
    response = api.get("/api/agent-search", params={"q": "no agent could ever match this"})
    assert response.status_code == 200
    for item in response.json()["agents"]:
        assert item["final_score"] > 0 or item["query_fit"] == 0
