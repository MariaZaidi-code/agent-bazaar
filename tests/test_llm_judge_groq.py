"""LLM evidence judge regression: DocumentJudgement kwarg + sync JSON path."""

from __future__ import annotations

from types import SimpleNamespace

from app.config import Settings
from app.core.cache import Cache
from app.core.llm import LLMClient
from src.agent_bazaar_auditor.enums import DocStance
from src.agent_bazaar_auditor.llm_judge import LLMJudgement


class _FakeLLM:
    enabled = True

    def complete_json(self, prompt, system=None, max_tokens=512):
        return {"label": "Supported", "rationale": "documentation supports the claim", "confidence": "high"}


def test_llm_judgement_builds_document_judgement_with_quote_field():
    judge = LLMJudgement(_FakeLLM())
    claim = SimpleNamespace(text="The API supports pagination")
    result = judge.judge(claim, ["The API supports pagination via cursor"])
    assert result.stance is DocStance.SUPPORTS
    assert "documentation supports the claim" in result.quote
    assert result.score == 0.9


def test_app_llm_client_stays_async_only_for_auditor_wiring(tmp_path):
    # The FastAPI LLMClient must not grow a blocking sync complete_json:
    # services.py only wraps sync clients in LLMJudgement, so the app keeps
    # the fast deterministic auditor while Groq serves planner/reflection.
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime")
    client = LLMClient(settings, Cache(tmp_path / "cache.db"))
    assert client.enabled is False
    assert not hasattr(client, "complete_json")
