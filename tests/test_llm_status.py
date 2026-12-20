"""Provider status and probe tests: honest labels, never a key."""

from __future__ import annotations

import asyncio

import httpx

from app.config import Settings
from app.core.llm import LLMClient


def _run(coro):
    return asyncio.run(coro)


def test_disabled_provider_reports_disabled(services) -> None:
    result = _run(services.llm.probe())
    assert result["status"] == "disabled"
    assert result["enabled"] is False
    assert "api_key" not in result


def test_groq_without_key_reports_missing_api_key(services) -> None:
    settings = services.settings.model_copy(
        update={"llm_provider": "groq", "llm_api_key": None, "llm_base_url": "https://api.groq.com/openai/v1"}
    )
    client = LLMClient(settings, services.cache)
    result = _run(client.probe())
    assert result["status"] == "missing_api_key"
    assert result["enabled"] is False
    assert "GROQ_API_KEY" in result["detail"]


def test_groq_probe_ready_and_auth_failed_without_leaking_key(services, monkeypatch) -> None:
    settings = services.settings.model_copy(
        update={
            "llm_provider": "groq",
            "llm_api_key": "test-secret-value",
            "llm_base_url": "https://api.groq.com/openai/v1",
            "llm_model": "test-model",
        }
    )
    client = LLMClient(settings, services.cache)

    calls: list[str] = []

    class FakeResponse:
        def __init__(self, status_code: int, payload: dict | None = None) -> None:
            self.status_code = status_code
            self._payload = payload or {}

        def json(self) -> dict:
            return self._payload

    class FakeAsyncClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, url, headers=None):
            calls.append(url)
            assert headers and headers["Authorization"].startswith("Bearer ")
            if fake_mode["status"] == 200:
                return FakeResponse(200, {"data": [{"id": "test-model"}]})
            return FakeResponse(fake_mode["status"])

    fake_mode = {"status": 200}
    monkeypatch.setattr(httpx, "AsyncClient", FakeAsyncClient)

    ready = _run(client.probe())
    assert ready["status"] == "ready"
    assert ready["model_available"] is True
    assert calls and calls[0] == "https://api.groq.com/openai/v1/models"
    assert "test-secret-value" not in str(ready)

    fake_mode["status"] = 401
    failed = _run(client.probe())
    assert failed["status"] == "auth_failed"
    assert "test-secret-value" not in str(failed)
