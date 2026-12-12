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
