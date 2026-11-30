"""Phase 10 marketplace + routing tests."""

from __future__ import annotations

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
