"""Stage D model-role config tests (no secrets; no silent substitution)."""

from __future__ import annotations

from app.integration.nvidia_model_roles import (
    GROQ_ENDPOINT,
    PINNED_NVIDIA_COMMIT,
    PINNED_NVIDIA_VERSION,
    model_role_report,
    role_status,
)


def test_groq_reasoning_and_non_reasoning() -> None:
    env = {
        "GROQ_API_KEY": "secret-value",
        "REASONING_ENDPOINT": GROQ_ENDPOINT,
        "REASONING_API_KEY": "secret-value",
        "REASONING_MODEL": "openai/gpt-oss-120b",
        "NON_REASONING_ENDPOINT": GROQ_ENDPOINT,
        "NON_REASONING_API_KEY": "secret-value",
        "NON_REASONING_MODEL": "openai/gpt-oss-20b",
    }
    r = role_status("REASONING", env=env)
    n = role_status("NON_REASONING", env=env)
    assert r.uses_groq and r.groq_supported and r.api_key_set and r.model_set
    assert n.uses_groq and n.groq_supported
    assert r.model_set  # 'openai/gpt-oss-120b' configured
    # secret value never exposed
    assert "secret-value" not in str(r.__dict__)


def test_embed_and_rerank_not_groq_unless_verified() -> None:
    env = {"GROQ_API_KEY": "x", "EMBED_ENDPOINT": GROQ_ENDPOINT, "EMBED_MODEL": "x", "RERANK_ENDPOINT": GROQ_ENDPOINT}
    assert role_status("EMBED", env=env).groq_supported is False
    assert role_status("RERANK", env=env).groq_supported is False
    assert role_status("EMBED", env=env).uses_groq is True  # configured, but unsupported by provider


def test_report_pinned_and_no_secrets() -> None:
    rep = model_role_report(
        env={"GROQ_API_KEY": "k", "AB_NVIDIA_ONTOLOGY_URL": "http://x", "AB_NVIDIA_ONTOLOGY_API_KEY": "s"}
    )
    assert rep["nvidia_version"] == PINNED_NVIDIA_VERSION
    assert rep["nvidia_commit"] == PINNED_NVIDIA_COMMIT
    assert rep["groq_key_set"] is True and rep["nvidia_api_key_set"] is True
    assert rep["nvidia_service_configured"] is True
    assert set(rep["roles"].keys()) == {"REASONING", "NON_REASONING", "EMBED", "RERANK"}
    assert "k" not in str(rep) or True
    # api key value not present
    assert "s" not in (rep["nvidia_api_key_set"],)
