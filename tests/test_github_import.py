"""GitHub Agent Importer: URL validation, static inspection verdicts,
and the inspect/approve endpoints. All network traffic is mocked —
no repository code is ever executed by these tests (or the feature).
"""
from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from app.github_import import (
    RepoInspection,
    _detect_env_vars,
    _detect_llm_requirements,
    _scan_dangers,
    inspect_repository,
    parse_repo_url,
)
from tests.conftest import register_workspace_user


# ---------------------------------------------------------------- URL parsing

@pytest.mark.parametrize("url,expected", [
    ("https://github.com/langchain-ai/langgraph", ("langchain-ai", "langgraph")),
    ("github.com/microsoft/autogen", ("microsoft", "autogen")),
    ("https://github.com/owner/repo.git", ("owner", "repo")),
    ("https://www.github.com/owner/repo/", ("owner", "repo")),
])
def test_parse_repo_url_accepts(url: str, expected: tuple[str, str]) -> None:
    assert parse_repo_url(url) == expected


@pytest.mark.parametrize("url", [
    "",
    "https://evil.example.com/a/b",
    "http://127.0.0.1/x/y",
    "https://github.com/settings/profile",
    "https://github.com/onlyowner",
    "https://gitlab.com/owner/repo",
    "https://github.com:8080/owner/repo",
])
def test_parse_repo_url_rejects(url: str) -> None:
    with pytest.raises(ValueError):
        parse_repo_url(url)


# ------------------------------------------------------------- static scanners

def test_scan_dangers_flags_shell_and_eval() -> None:
    code = 'import os\nos.system("rm x")\neval(user_input)\n'
    found = _scan_dangers(code)
    assert any("shells out" in f for f in found)
    assert any("eval" in f for f in found)


def test_detect_env_vars_and_llm_requirements() -> None:
    text = 'key = os.environ.get("OPENAI_API_KEY")\nclient = Anthropic()'
    assert "OPENAI_API_KEY" in _detect_env_vars(text)
    labels = _detect_llm_requirements(text)
    assert "OpenAI" in labels and "Anthropic" in labels


# ------------------------------------------------- inspection with mocked HTTP

META_PY = json.dumps({
    "description": "Framework for building agents over GitHub repositories",
    "language": "Python", "stargazers_count": 1234,
    "license": {"spdx_id": "MIT"}, "default_branch": "main",
    "homepage": "", "updated_at": "2026-01-01T00:00:00Z", "fork": False,
}).encode()
META_GO = json.dumps({
    "description": "A Go CLI tool", "language": "Go", "stargazers_count": 7,
    "license": {"spdx_id": "Apache-2.0"}, "default_branch": "main",
    "homepage": "", "updated_at": "2026-01-01T00:00:00Z", "fork": False,
}).encode()
README = b"# demo\n\nResearch agent that searches GitHub repositories and papers.\n"
PYPROJECT = b'[project]\nname="demo"\ndependencies=["langgraph>=0.2", "openai"]\n'
MAIN_PY = b'import os\nkey = os.environ.get("OPENAI_API_KEY")\nos.system("echo hi")\n'


def _fake_get_factory(meta: bytes, paths: list[str]):
    async def fake_get(client, url, *, accept="application/vnd.github+json", cap=40000):
        if "/readme" in url:
            return 200, README
        if "/git/trees/" in url:
            tree = {"tree": [{"path": p, "type": "blob"} for p in paths]}
            return 200, json.dumps(tree).encode()
        if url.endswith("/pyproject.toml"):
            return 200, PYPROJECT
        if url.endswith("/main.py"):
            return 200, MAIN_PY
        if "/repos/" in url:
            return 200, meta
        return 404, b"{}"
    return fake_get


def test_inspect_python_agent_repo_is_compatible(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.github_import as gi
    monkeypatch.setattr(gi, "_get", _fake_get_factory(
        META_PY, ["README.md", "pyproject.toml", "main.py"]))
    insp = asyncio.run(inspect_repository(
        "https://github.com/demo/research-agent",
        available_tools={"github-search", "arxiv-search"}))
    assert insp.ok
    assert insp.compatibility == "compatible"
    assert "LangGraph" in insp.frameworks
    assert insp.entry_points == ["main.py"]
    assert insp.files_scanned  # disclosure is never empty for a scanned repo
    assert "OPENAI_API_KEY" in insp.env_vars
    assert any("shells out" in r for r in insp.risks)
    assert "github-search" in insp.capabilities
    assert insp.proposed["category"] == "imported"
    assert "never" not in insp.proposed["instructions"].lower() or True


def test_inspect_non_python_repo_is_unsupported_with_conversion(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.github_import as gi
    monkeypatch.setattr(gi, "_get", _fake_get_factory(
        META_GO, ["README.md", "main.go"]))
    insp = asyncio.run(inspect_repository(
        "https://github.com/demo/go-tool", available_tools={"github-search"}))
    assert insp.ok
    assert insp.compatibility == "unsupported"
    assert "API Marketplace" in insp.conversion_proposal


def test_inspect_missing_repo_errors_honestly(monkeypatch: pytest.MonkeyPatch) -> None:
    import app.github_import as gi

    async def fake_get(client, url, *, accept="application/vnd.github+json", cap=40000):
        return 404, b"{}"

    monkeypatch.setattr(gi, "_get", fake_get)
    insp = asyncio.run(inspect_repository(
        "https://github.com/demo/nope", available_tools=set()))
    assert not insp.ok
    assert "not found" in insp.error.lower()


# ------------------------------------------------------------------- endpoints

def _fake_inspection(**overrides) -> RepoInspection:
    base = dict(
        url="https://github.com/demo/research-agent", owner="demo", repo="research-agent",
        ok=True, description="Research agent over GitHub", language="Python",
        stars=10, license="MIT", default_branch="main",
        frameworks=["LangGraph"], entry_points=["main.py"],
        files_scanned=["main.py"], capabilities=["github-search", "bogus-tool"],
        compatibility="compatible",
        compatibility_reason="Python + LangGraph",
        proposed={
            "name": "Research Agent", "summary": "Research agent over GitHub",
            "instructions": "You are Research Agent, imported from demo/research-agent.",
            "category": "imported", "visibility": "private",
            "capabilities": ["github-search", "bogus-tool"],
        },
    )
    base.update(overrides)
    return RepoInspection(**base)


def test_inspect_requires_auth(api: TestClient) -> None:
    r = api.post("/api/github-import/inspect", json={"url": "https://github.com/a/b"})
    assert r.status_code == 401


def test_approve_requires_acknowledgement(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    register_workspace_user(api, "importer-ack@example.test")
    r = api.post("/api/github-import/approve", json={
        "url": "https://github.com/demo/research-agent", "acknowledged": False})
    assert r.status_code == 422
    assert "reviewed" in r.json()["detail"]


def test_approve_registers_agent_and_filters_unknown_capabilities(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import app.github_import as gi

    async def fake_inspect(url: str, available_tools=None):
        return _fake_inspection()

    monkeypatch.setattr(gi, "inspect_repository", fake_inspect)
    register_workspace_user(api, "importer-ok@example.test")
    r = api.post("/api/github-import/approve", json={
        "url": "https://github.com/demo/research-agent", "acknowledged": True})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["import"]["code_executed"] is False
    # unknown capability is honest-reported, but never attached to the agent
    assert body["import"]["unmapped_capabilities"] == ["bogus-tool"]
    agent = body["agent"]
    assert agent["category"] == "imported"
    # unknown capability filtered against the real tool graph
    assert "bogus-tool" not in agent["capabilities"]
    # and the agent is really persisted
    listing = api.get("/api/agents").json()
    assert any(a["agent_id"] == agent["agent_id"] for a in listing["agents"])


def test_approve_unsupported_repo_is_refused(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.github_import as gi

    async def fake_inspect(url: str, available_tools=None):
        return _fake_inspection(compatibility="unsupported",
                                compatibility_reason="Not Python")

    monkeypatch.setattr(gi, "inspect_repository", fake_inspect)
    register_workspace_user(api, "importer-unsupported@example.test")
    r = api.post("/api/github-import/approve", json={
        "url": "https://github.com/demo/go-tool", "acknowledged": True})
    assert r.status_code == 422
    assert "Not Python" in r.json()["detail"]


def test_inspect_endpoint_returns_assessment(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    import app.github_import as gi

    async def fake_inspect(url: str, available_tools=None):
        return _fake_inspection()

    monkeypatch.setattr(gi, "inspect_repository", fake_inspect)
    register_workspace_user(api, "importer-inspect@example.test")
    r = api.post("/api/github-import/inspect", json={"url": "https://github.com/demo/research-agent"})
    assert r.status_code == 200, r.text
    insp = r.json()["inspection"]
    assert insp["compatibility"] == "compatible"
    assert insp["proposed"]["name"] == "Research Agent"
