"""Groq env bridge: the existing GROQ_API_KEY is reused server-side only."""

from __future__ import annotations

import pytest

from app.config import Settings
from app.core.cache import Cache
from app.core.llm import LLMClient


@pytest.fixture(autouse=True)
def _clean_llm_env(monkeypatch):
    for name in ("AB_LLM_PROVIDER", "AB_LLM_API_KEY", "AB_LLM_MODEL", "AB_LLM_BASE_URL"):
        monkeypatch.delenv(name, raising=False)
    yield


def test_explicit_groq_provider_bridges_existing_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key-for-test")
    monkeypatch.setenv("AB_LLM_PROVIDER", "groq")
    settings = Settings(offline_mode=False, runtime_dir=tmp_path / "runtime")
    assert settings.llm_provider == "groq"
    assert settings.llm_api_key == "fake-groq-key-for-test"
    assert settings.llm_model == "qwen/qwen3.8-27b"
    assert settings.llm_base_url == "https://api.groq.com/openai/v1"
    assert LLMClient(settings, Cache(tmp_path / "cache.db")).enabled is True


def test_groq_auto_enables_for_live_app_when_key_present(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key-for-test")
    settings = Settings(offline_mode=False, runtime_dir=tmp_path / "runtime")
    assert settings.llm_provider == "groq"
    assert settings.llm_api_key == "fake-groq-key-for-test"
    assert settings.llm_model == "qwen/qwen3.8-27b"


def test_groq_never_auto_enables_offline(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key-for-test")
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime")
    assert settings.llm_provider == "none"
    assert settings.llm_api_key is None
    assert LLMClient(settings, Cache(tmp_path / "cache.db")).enabled is False


def test_explicit_none_provider_wins_over_groq_key(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "fake-groq-key-for-test")
    monkeypatch.setenv("AB_LLM_PROVIDER", "none")
    settings = Settings(offline_mode=False, runtime_dir=tmp_path / "runtime")
    assert settings.llm_provider == "none"
    assert settings.llm_api_key is None


def test_explicit_ab_key_wins_over_groq_env(tmp_path, monkeypatch):
    monkeypatch.setenv("GROQ_API_KEY", "env-groq-key")
    monkeypatch.setenv("AB_LLM_API_KEY", "explicit-ab-key")
    monkeypatch.setenv("AB_LLM_PROVIDER", "groq")
    settings = Settings(offline_mode=False, runtime_dir=tmp_path / "runtime")
    assert settings.llm_api_key == "explicit-ab-key"
