"""Directive-2 fixes: fixture-cache poisoning + NL capability discovery."""
from __future__ import annotations

import pytest

from app.config import Settings
from app.core.cache import Cache, make_key
from app.providers.base import BaseProvider
from app.schemas import ConceptSpec, ToolSpec
from tests.conftest import services as _services_fixture  # noqa: F401  (re-exported fixture)


class _StubProvider(BaseProvider):
    async def execute(self, params):
        return {"result": {"live": True}}

    async def offline(self, params):
        return {"result": {"fixture": True}}


def _spec() -> ToolSpec:
    return ToolSpec(
        id="stub-tool",
        name="Stub",
        provider_id="stub",
        description="stub",
        capability="StubCapability",
        outputs=[ConceptSpec(concept="Result", name="result", datatype="object", required=True)],
        is_executable=True,
    )


async def test_live_mode_never_serves_cached_fixture(tmp_path):
    settings = Settings(offline_mode=False, runtime_dir=tmp_path / "r")
    cache = Cache(tmp_path / "cache.db")
    provider = _StubProvider(_spec(), settings, cache)
    key = make_key(f"provider:{provider.provider_id}", {})
    cache.set(key, {"result": {"fixture": True}}, source="fixture")
    response = await provider.call({})
    assert response.status == "success"
    assert response.data == {"result": {"live": True}}
    assert response.source == "live"


async def test_offline_mode_serves_cached_fixture(tmp_path):
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "r")
    cache = Cache(tmp_path / "cache.db")
    provider = _StubProvider(_spec(), settings, cache)
    key = make_key(f"provider:{provider.provider_id}", {})
    cache.set(key, {"result": {"fixture": True}}, source="fixture")
    response = await provider.call({})
    assert response.status == "success"
    assert response.data == {"result": {"fixture": True}}


async def test_discovery_fallback_answers_capability_search(services):
    result = await services.client.run("best tool to analyze trend")
    # Ranked suggestions are NOT an executed answer: the task honestly
    # reports failed (with the candidates preserved in the answer text).
    assert result.status.value == "failed", result.error
    answer = result.answer.lower()
    # The registry list header is branch-dependent: a lexical hit is labelled
    # "closest matching capabilities", a vocabulary-only hit is explicitly
    # downgraded to "weak vocabulary matches … likely not what you need".
    # Either way the candidates must be present and marked as not executed.
    assert "closest matching capabilities" in answer or "weak vocabulary matches" in answer
    assert "not executed" in answer
    assert any("ranked capability" in w for w in result.warnings)


async def test_discovery_fallback_no_match_still_fails_honestly(services):
    result = await services.client.run("zzqqxxyy gibberish unknownterm")
    assert result.status.value == "failed"
    assert "could not decompose" in (result.error or "")


async def test_runtime_registered_tool_becomes_retrievable(services):
    """Tools registered after startup (workspace/OpenAPI conversions) must be
    discoverable by the retriever without a restart (lazy index rebuild)."""
    from app.providers.base import BaseProvider
    from app.providers.openapi_tool import build_operation_provider
    from app.schemas import ConceptSpec, ToolSpec

    class _StubProvider(BaseProvider):
        async def execute(self, params):
            return {"result": {"ok": True}}

        async def offline(self, params):
            return {"result": {"ok": True}}

    spec = ToolSpec(
        id="runtime-probe-tool",
        name="Runtime Probe Zebra Tool",
        provider_id="runtime-probe",
        description="Zebra quorum probe tool for runtime registration checks.",
        capability="GetWeatherForecast",
        inputs=[ConceptSpec(concept="Coordinates", name="latitude", datatype="number", required=True)],
        outputs=[ConceptSpec(concept="Temperature", name="temperature", datatype="object", required=True)],
        keywords=["zebra", "quorum"],
        is_executable=True,
    )
    provider = _StubProvider(spec, services.providers.settings, services.providers.cache)
    services.providers.register(provider)
    hits = services.retriever.search("zebra quorum probe", top_k=5, capability="GetWeatherForecast")
    assert any(tool.id == "runtime-probe-tool" for tool, _, _ in hits), [t.id for t, _, _ in hits]


async def test_quote_task_executes_advice_capability(services):
    """Directive-2 Test B: 'Get a quote...' decomposes and EXECUTES (not discovery)."""
    result = await services.client.run("Get a quote and summarize the result")
    assert result.status.value == "completed", result.error
    tool_ids = [step.tool_id for step in result.plan.steps] if result.plan else []
    assert any(getattr(step, "capability", "") == "GetQuote" for step in result.plan.steps), tool_ids
    # The answer must contain the executed tool's own returned text (any
    # GetQuote provider), never an empty synthesis.
    assert result.answer and "No step produced an answer" not in result.answer
    outputs = " ".join(str(step.output or {}) for step in result.plan.steps)
    assert any(fragment in outputs for fragment in (result.answer.split(": ", 1)[-1][:30],)), result.answer
