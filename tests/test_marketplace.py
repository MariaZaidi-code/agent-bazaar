"""Agent Marketplace: listing facets, NL discovery, detail, compare, install."""

from __future__ import annotations

from tests.conftest import register_workspace_user


def _seed(api, name="Local Weather Guide", summary="Gets a local forecast and explains it in plain language.", category="research", capabilities=None, email="builder@example.test"):
    created = api.post(
        "/api/agents",
        json={
            "name": name,
            "summary": summary,
            "instructions": "Use the declared capabilities and summarize the useful details.",
            "category": category,
            "visibility": "public",
            "capabilities": capabilities if capabilities is not None else ["open-meteo-forecast"],
        },
    )
    assert created.status_code == 200, created.text
    agent = created.json()["agent"]
    assert api.post(f"/api/agents/{agent['agent_id']}/publish").status_code == 200
    return agent


def test_marketplace_listing_filters_pagination_and_facets(api):
    register_workspace_user(api, "builder@example.test")
    a1 = _seed(api)
    _seed(api, name="Geocode Helper", summary="Resolves place names to coordinates.", category="research", capabilities=["nominatim-geocode"])

    body = api.get("/api/marketplace/agents").json()
    # One seeded published weather agent ships in a fresh catalogue.
    assert body["total"] >= 3
    assert body["page"] == 1 and body["page_size"] == 12
    assert {"research", "data-analytics", "documents"} <= {c["name"] for c in body["categories"]}
    assert any(c["id"] == "open-meteo-forecast" for c in body["capabilities"])
    assert any(p["id"] == "open-meteo" for p in body["providers"])

    filtered = api.get("/api/marketplace/agents", params={"q": "Geocode Helper"}).json()
    assert filtered["total"] == 1
    assert filtered["agents"][0]["name"] == "Geocode Helper"
    dep = filtered["agents"][0]["dependencies"][0]
    assert dep["status"] == "available" and dep["provider_id"]
    assert "trust_summary" in filtered["agents"][0]
    assert filtered["agents"][0]["install_status"]["installed"] is False

    paged = api.get("/api/marketplace/agents", params={"page_size": 1, "page": 2}).json()
    assert paged["total"] == body["total"] and paged["pages"] == body["total"] and len(paged["agents"]) == 1
    assert paged["agents"][0]["agent_id"] != api.get("/api/marketplace/agents", params={"page_size": 1}).json()["agents"][0]["agent_id"]

    by_cap = api.get("/api/marketplace/agents", params={"capability": "nominatim-geocode"}).json()
    # The seeded weather agent also declares geocoding.
    assert by_cap["total"] >= 2
    assert "Geocode Helper" in {item["name"] for item in by_cap["agents"]}


def test_marketplace_detail_compare_and_install_check(api):
    register_workspace_user(api, "builder@example.test")
    a1 = _seed(api)
    a2 = _seed(api, name="Geocode Helper", summary="Resolves place names to coordinates.", capabilities=["nominatim-geocode"])

    detail = api.get(f"/api/marketplace/agents/{a1['agent_id']}")
    assert detail.status_code == 200, detail.text
    agent = detail.json()["agent"]
    assert agent["supported_operations"]
    assert agent["examples"]
    assert "owner_user_id" not in agent and "workspace_id" not in agent

    check = api.get(f"/api/marketplace/agents/{a1['agent_id']}/install-check")
    assert check.status_code == 200
    assert check.json()["eligible"] is True
    assert check.json()["already_installed"] is False

    compare = api.get("/api/marketplace/compare", params={"ids": f"{a1['agent_id']},{a2['agent_id']}"})
    assert compare.status_code == 200, compare.text
    body = compare.json()
    assert body["count"] == 2
    cap_row = next(r for r in body["comparison"] if r["field"] == "capabilities")
    assert cap_row["differs"] is True

    assert api.get("/api/marketplace/compare", params={"ids": a1["agent_id"]}).status_code == 422
    assert api.get("/api/marketplace/agents/nope").status_code == 404


def test_marketplace_install_without_version_and_duplicate(api):
    register_workspace_user(api, "builder@example.test")
    agent = _seed(api)

    first = api.post(f"/api/agents/{agent['agent_id']}/install", json={})
    assert first.status_code == 200, first.text
    assert first.json()["created"] is True
    assert first.json()["already_installed"] is False
    inst_id = first.json()["installation"]["installation_id"]

    second = api.post(f"/api/agents/{agent['agent_id']}/install", json={})
    assert second.status_code == 200
    assert second.json()["already_installed"] is True

    installations = api.get("/api/installations").json()["installations"]
    assert len([i for i in installations if i["agent_id"] == agent["agent_id"]]) == 1
    assert installations[0]["installation_id"] == inst_id

    listing = api.get("/api/marketplace/agents").json()
    assert listing["agents"][0]["install_status"]["installed"] is True
    assert api.get("/api/marketplace/agents", params={"installed_only": True}).json()["total"] == 1


def test_marketplace_natural_language_discover(api):
    register_workspace_user(api, "builder@example.test")
    _seed(api)
    _seed(api, name="Recipe Finder", summary="Finds recipes to cook at home.", category="lifestyle", capabilities=[])

    response = api.post("/api/marketplace/discover", json={"q": "I need an agent that can check the weather forecast for a place"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["query"]
    assert body["agents"], body
    top = body["agents"][0]
    assert top["name"] == "Local Weather Guide"
    assert top["matched_terms"]
    assert "weather" in top["matched_terms"] or "forecast" in top["matched_terms"]
    assert top["reasoning"]
    assert top["dependencies"]
    assert "provider_matches" in body and "concepts" in body

    assert api.post("/api/marketplace/discover", json={"q": "x"}).status_code == 422


def test_marketplace_workspace_isolation(api):
    register_workspace_user(api, "owner@example.test")
    agent = _seed(api, email="owner@example.test")
    api.post(f"/api/agents/{agent['agent_id']}/install", json={})

    api.post("/api/auth/logout")
    register_workspace_user(api, "other@example.test")
    # Published public agent is discoverable, but not installed for this workspace.
    listing = api.get("/api/marketplace/agents").json()
    mine = next(item for item in listing["agents"] if item["agent_id"] == agent["agent_id"])
    assert mine["install_status"]["installed"] is False
    assert api.get("/api/marketplace/agents", params={"installed_only": True}).json()["total"] == 0
    # Unauthenticated listing still works for published agents.
    api.post("/api/auth/logout")
    anon = api.get("/api/marketplace/agents").json()
    assert any(item["agent_id"] == agent["agent_id"] for item in anon["agents"])
    assert api.get(f"/api/marketplace/agents/{agent['agent_id']}/install-check").status_code == 401


# --- Phase 10 capability marketplace + routing (pre-existing coverage) ------

from app.a2a import A2ATask, Broker
from app.a2a.marketplace import CapabilityMarketplace, Listing, marketplace_listings_from_capabilities
from app.agents.agent_registry import AgentSpec


def _ok(_p: dict) -> dict:
    return {"ok": True}


def test_match_ranked_trust_evidence_and_min_trust() -> None:
    m = CapabilityMarketplace()
    m.list(Listing(provider="a", capability="GetWeatherForecast", trust=0.5, evidence=[]))
    m.list(Listing(provider="b", capability="GetWeatherForecast", trust=0.9, evidence=["sha256:x"]))
    m.list(Listing(provider="c", capability="Other", trust=1.0))
    res = m.match("getweatherforecast")
    assert [x.listing.provider for x in res] == ["b", "a"]
    assert res[0].score >= res[1].score
    assert m.match("GetWeatherForecast", min_trust=0.95) == []
    assert [x.listing.provider for x in m.match("GetWeatherForecast", require_evidence=True)] == ["b"]


def test_route_prefers_best_match_then_broker() -> None:
    broker = Broker()
    broker.register_agent(AgentSpec(name="b", capability="GetWeatherForecast", description="", handler=_ok))
    m = CapabilityMarketplace(broker=broker)
    m.list(Listing(provider="b", capability="GetWeatherForecast", trust=0.9, evidence=["e"]))
    msg = m.route(A2ATask(capability="GetWeatherForecast", payload={}))
    assert msg.kind == "result" and msg.sender == "b"


def test_helper_from_capabilities() -> None:
    listings = marketplace_listings_from_capabilities("p", ["A", "B"], trust=0.3, evidence=["x"])
    assert {item.capability for item in listings} == {"A", "B"}
    assert all(item.trust == 0.3 and item.evidence == ["x"] for item in listings)


# --- catalogue diversity + installation removal lifecycle --------------------


def test_seeded_catalogue_is_diverse_and_real(api):
    # Unauthenticated (guest) view of a fresh catalogue: many categories, and
    # every seeded agent's dependencies resolve in the real tool catalogue.
    body = api.get("/api/marketplace/agents", params={"page_size": 100}).json()
    seeded = [a for a in body["agents"] if a["agent_id"].startswith("agent_")]
    categories = {a["category"] for a in seeded}
    assert len(seeded) >= 10, [a["name"] for a in seeded]
    assert len(categories) >= 6, categories
    assert {"research", "data-analytics", "documents", "business-intelligence", "coding", "communication"} <= categories
    for agent in seeded:
        assert agent["capabilities"], agent["name"]
        unresolved = [d for d in agent["dependencies"] if d["status"] != "available"]
        assert not unresolved, (agent["name"], unresolved)


def test_remove_installation_preserves_history_and_allows_reinstall(api):
    register_workspace_user(api, "remover@example.test")
    agent = _seed(api)
    installed = api.post(f"/api/agents/{agent['agent_id']}/install", json={}).json()["installation"]
    run = api.post(f"/api/installations/{installed['installation_id']}/runs", json={"task": "Get the weather forecast for Paris"})
    assert run.status_code == 200, run.text
    task_id = run.json()["run"]["task_id"]

    removed = api.delete(f"/api/installations/{installed['installation_id']}")
    assert removed.status_code == 200, removed.text
    assert removed.json()["removed"] is True
    assert api.get("/api/installations").json()["installations"] == []
    # Execution record survives removal.
    assert api.get(f"/api/tasks/{task_id}").status_code == 200
    # Second removal is an honest 404; marketplace shows not installed again.
    assert api.delete(f"/api/installations/{installed['installation_id']}").status_code == 404
    listing = api.get("/api/marketplace/agents", params={"q": "Local Weather Guide"}).json()
    mine = next(item for item in listing["agents"] if item["agent_id"] == agent["agent_id"])
    assert mine["install_status"]["installed"] is False
    # Reinstall works and creates a fresh installation id.
    again = api.post(f"/api/agents/{agent['agent_id']}/install", json={}).json()
    assert again["created"] is True
    assert again["installation"]["installation_id"] != installed["installation_id"]
