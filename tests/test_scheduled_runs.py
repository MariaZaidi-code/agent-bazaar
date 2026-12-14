from __future__ import annotations

from app.config import Settings
from app.main import create_app
from tests.conftest import BrowserTestClient, register_workspace_user


def test_scheduled_runs(tmp_path) -> None:
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    with BrowserTestClient(create_app(settings)) as api:
        register_workspace_user(api)
        response = api.post("/api/schedules", json={"task": "What is the weather in Paris?", "cadence": "hourly"})
        assert response.status_code == 200
        created = response.json()["schedule"]
        assert api.get("/api/schedules").json()["schedules"]
        assert api.delete(f"/api/schedules/{created['schedule_id']}").status_code == 200


def test_schedule_pause_edit_and_run_now(tmp_path) -> None:
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    with BrowserTestClient(create_app(settings)) as api:
        register_workspace_user(api)
        created = api.post(
            "/api/schedules", json={"task": "What is the weather in Paris?", "cadence": "hourly"}
        ).json()["schedule"]
        sid = created["schedule_id"]

        paused = api.patch(f"/api/schedules/{sid}", json={"enabled": False})
        assert paused.status_code == 200, paused.text
        assert paused.json()["schedule"]["enabled"] is False

        edited = api.patch(
            f"/api/schedules/{sid}",
            json={"task": "What is the weather in Berlin?", "cadence": "daily", "enabled": True},
        )
        assert edited.status_code == 200, edited.text
        assert edited.json()["schedule"]["task"] == "What is the weather in Berlin?"
        assert edited.json()["schedule"]["cadence"] == "daily"
        assert edited.json()["schedule"]["enabled"] is True

        # Manual trigger runs immediately even though next_run_at is in the future.
        ran = api.post(f"/api/schedules/{sid}/run-now", json={})
        assert ran.status_code == 200, ran.text
        assert ran.json()["status"] == "completed"
        assert ran.json()["task_id"]
        recent = api.get("/api/tasks/recent").json()["tasks"]
        assert any(task["task_id"] == ran.json()["task_id"] for task in recent)

        # Another workspace cannot mutate this schedule.
        api.post("/api/auth/logout")
        register_workspace_user(api, "other-sched@example.test")
        assert api.patch(f"/api/schedules/{sid}", json={"enabled": False}).status_code == 404
        assert api.post(f"/api/schedules/{sid}/run-now", json={}).status_code in {403, 404}


def test_schedule_bound_to_workflow_runs_it(tmp_path) -> None:
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime", rate_limit_enabled=False)
    with BrowserTestClient(create_app(settings)) as api:
        register_workspace_user(api, "wfsched@example.test")
        agent = api.post(
            "/api/agents",
            json={
                "name": "Weather step",
                "summary": "Get local weather",
                "instructions": "Summarize weather",
                "capabilities": ["open-meteo-forecast", "nominatim-geocode"],
            },
        ).json()["agent"]
        published = api.post(f"/api/agents/{agent['agent_id']}/publish").json()["agent"]
        installation = api.post(
            f"/api/agents/{agent['agent_id']}/install", json={"version_id": published["version_id"]}
        ).json()["installation"]
        saved = api.post(
            "/api/workflows/graph",
            json={
                "name": "Scheduled forecast",
                "graph": {
                    "nodes": [
                        {"id": "weather", "installation_id": installation["installation_id"], "depends_on": []}
                    ]
                },
            },
        )
        assert saved.status_code == 200, saved.text
        workflow_id = saved.json()["workflow"]["workflow_id"]

        bound = api.post(
            "/api/schedules",
            json={
                "task": "Get the weather forecast for Paris",
                "cadence": "hourly",
                "workflow_id": workflow_id,
            },
        )
        assert bound.status_code == 200, bound.text
        assert bound.json()["schedule"]["workflow_id"] == workflow_id

        missing = api.post(
            "/api/schedules",
            json={"task": "Get the weather forecast for Paris", "cadence": "hourly", "workflow_id": "wfg_nope"},
        )
        assert missing.status_code == 404

        ran = api.post(f"/api/schedules/{bound.json()['schedule']['schedule_id']}/run-now", json={})
        assert ran.status_code == 200, ran.text
        assert ran.json()["workflow_id"] == workflow_id
        assert ran.json()["status"] == "completed"
        runs = api.get(f"/api/workflows/{workflow_id}/runs").json()
        rows = runs if isinstance(runs, list) else runs.get("runs", [])
        assert any(row["workflow_run_id"] == ran.json()["task_id"] for row in rows)
