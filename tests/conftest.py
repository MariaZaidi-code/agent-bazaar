from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.services import AppServices, build_services


class BrowserTestClient(TestClient):
    """Mirror the browser API helper's CSRF header on cookie-authenticated writes."""

    def request(self, method: str, url: str, **kwargs):
        if method.upper() in {"POST", "PUT", "PATCH", "DELETE"} and self.cookies.get("ab_session"):
            headers = dict(kwargs.get("headers") or {})
            if "X-CSRF-Token" not in headers:
                token = self.cookies.get("csrf_token")
                if token:
                    headers["X-CSRF-Token"] = token
                    kwargs["headers"] = headers
        return super().request(method, url, **kwargs)


def register_workspace_user(client: TestClient, email: str = "test@example.test") -> dict:
    response = client.post(
        "/api/auth/register",
        json={"email": email, "password": "correct-horse", "display_name": "Test User"},
    )
    assert response.status_code == 200, response.text
    return response.json()


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        offline_mode=True,
        runtime_dir=tmp_path / "runtime",
        breaker_failure_threshold=2,
        breaker_cooldown_seconds=1,
        request_timeout_seconds=5.0,
    )


@pytest.fixture
def services(settings: Settings) -> AppServices:
    return build_services(settings)


@pytest.fixture
def api(settings: Settings) -> Iterator[TestClient]:
    app = create_app(settings)
    app.state.services = build_services(settings)
    with BrowserTestClient(app) as client:
        yield client
