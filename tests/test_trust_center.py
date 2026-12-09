"""U8: Trust Center — registry listing source, why-per-signal detail, audit results.

Covers the exact payloads the new Trust Center sections consume:
GET /api/monitoring (trust registry rows + drift_alerts) and
GET /api/trust/{provider_id} (state, history with reasons, replay).
"""
from __future__ import annotations

from tests.conftest import register_workspace_user

TASK = "What is the temperature in Lahore tomorrow, and what is 200 USD in PKR?"

REGISTRY_KEYS = (
    "provider_id",
    "score",
    "successes",
    "failures",
    "evidence",
    "probes",
    "calls",
    "schema_pass",
    "ratings_count",
    "contradictions",
    "demoted",
    "updated_at",
)


def test_monitoring_exposes_registry_evidence_and_audit_records(api) -> None:
    # A completed task records real trust signals so the listing has rows.
    assert api.post("/api/tasks", json={"task": TASK}).status_code == 200

    response = api.get("/api/monitoring")
    assert response.status_code == 200
    payload = response.json()

    # Trust listing source: full registry rows with explainability fields.
    assert isinstance(payload["trust"], list)
    assert payload["trust"], "task execution must populate the trust registry"
    for row in payload["trust"]:
        for key in REGISTRY_KEYS:
            assert key in row, key
    evidenced = [row for row in payload["trust"] if float(row["evidence"]) > 0]
    assert evidenced, "executed providers must carry evidence"
    assert all(isinstance(row["demoted"], bool) for row in payload["trust"])

    # Audit results source: drift alert records (shape checked even when empty).
    assert isinstance(payload["drift_alerts"], list)
    for alert in payload["drift_alerts"]:
        for key in ("alert_id", "tool_id", "provider_id", "severity", "reasons", "detected_at"):
            assert key in alert, key
        assert alert["severity"] in {"low", "medium", "high"}
        assert isinstance(alert["reasons"], list)


def test_trust_detail_explains_every_recorded_signal(api) -> None:
    assert api.post("/api/tasks", json={"task": TASK}).status_code == 200
    monitoring = api.get("/api/monitoring").json()
    evidenced = [row for row in monitoring["trust"] if float(row["evidence"]) > 0]
    assert evidenced, "task execution must record at least one trust signal"
    provider_id = evidenced[0]["provider_id"]

    detail = api.get(f"/api/trust/{provider_id}")
    assert detail.status_code == 200
    payload = detail.json()

    state = payload["state"]
    assert state["provider_id"] == provider_id
    assert float(state["evidence"]) > 0
    assert isinstance(state["demoted"], bool)
    assert state["updated_at"]

    assert payload["history"], "history must contain the recorded signals"
    for row in payload["history"]:
        assert row["signal"]
        assert row["success"] in (0, 1), "SQLite stores the flag as 0/1"
        assert "weight" in row
        assert row["reason"], "every signal carries its why (reason)"
        assert row["source"]
        assert row["created_at"]

    replay = payload["replay"]
    assert replay["provider_id"] == provider_id
    assert isinstance(replay["matches"], bool)
    assert replay["updates"] >= 1
    assert "replayed_score" in replay and "current_score" in replay


def test_unknown_provider_shows_an_honest_default_prior(api) -> None:
    payload = api.get("/api/trust/no-such-provider-xyz").json()
    state = payload["state"]
    assert state["score"] == 0.5
    assert state["evidence"] == 0.0
    assert state["demoted"] is False
    assert state["updated_at"] is None
    assert payload["history"] == []
    replay = payload["replay"]
    assert replay["updates"] == 0
    assert replay["matches"] is True  # replayed prior equals the live prior


def test_audit_results_record_real_drift_findings(api) -> None:
    register_workspace_user(api, "trust-audit@test.example")
    assert api.post("/api/demo/drift/open-meteo-forecast").status_code == 200

    monitoring = api.get("/api/monitoring").json()
    alerts = monitoring["drift_alerts"]
    assert alerts, "drift detection must record an audit finding"
    finding = next((item for item in alerts if item["tool_id"] == "open-meteo-forecast"), None)
    assert finding is not None
    assert finding["severity"] in {"low", "medium", "high"}
    assert finding["reasons"], "a finding must state why it was recorded"
    assert finding["detected_at"]
    assert finding["alert_id"]


def test_trust_center_page_hosts_registry_and_audit_sections(api) -> None:
    page = api.get("/trust")
    assert page.status_code == 200
    html = page.text
    markers = (
        'id="trust-registry-panel"',
        'id="trust-registry-list"',
        'id="trust-registry-detail"',
        'id="trust-registry-count"',
        'id="trust-audit-panel"',
        'id="trust-audit-list"',
        'id="trust-audit-count"',
        "Trust registry",
        "Audit results",
        'href="/trust"',  # nav link preserved
        'id="trust-provider"',  # existing Trust history panel preserved
        'id="trust-leaderboard"',  # existing leaderboard preserved
    )
    for marker in markers:
        assert marker in html, marker


def test_trust_endpoints_are_read_only(api) -> None:
    for path in ("/api/monitoring", "/api/trust/some-provider"):
        assert api.post(path).status_code == 405, path
        assert api.delete(path).status_code == 405, path
