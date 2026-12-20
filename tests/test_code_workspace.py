from __future__ import annotations

import asyncio
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.agents import router as agent_router
from app.agents.planner import TaskPlanner
from app.config import Settings
from app.core.cache import Cache
from app.knowledge.ontology import Ontology
from app.providers.code_workspace import (
    CodeWorkspaceManager,
    CodeWorkspaceProvider,
    WorkspaceError,
)
from app.services import build_services
from tests.conftest import register_workspace_user


class StubLLM:
    """Returns scripted JSON edit plans and counts calls."""

    enabled = True
    tokens_total = 0
    provider = "stub"
    model = "stub"

    def __init__(self, plans: list[str]) -> None:
        self.plans = list(plans)
        self.calls = 0
        self.prompts: list[str] = []

    async def complete(self, prompt: str, **kwargs):
        self.prompts.append(prompt)
        text = self.plans[min(self.calls, len(self.plans) - 1)]
        self.calls += 1
        return SimpleNamespace(text=text, ok=True, error=None, tokens=1)


def make_settings(tmp_path: Path, **extra) -> Settings:
    return Settings(offline_mode=False, runtime_dir=tmp_path / "runtime", **extra)


def test_workspace_rejects_traversal_and_hidden_files(tmp_path: Path) -> None:
    manager = CodeWorkspaceManager(make_settings(tmp_path))
    manager.create_workspace("demo", {"app.py": "x = 1\n"})
    with pytest.raises(WorkspaceError):
        manager.read_file("demo", "../secrets.txt")
    with pytest.raises(WorkspaceError):
        manager.read_file("demo", ".env")
    with pytest.raises(WorkspaceError):
        manager.read_file("demo", "/etc/passwd")
    with pytest.raises(WorkspaceError):
        manager.write_file("demo", "evil.sh", "rm -rf /")
    with pytest.raises(WorkspaceError):
        manager.list_files("../outside")
    with pytest.raises(WorkspaceError):
        manager.list_files("missing")


def test_workspace_write_and_read_roundtrip(tmp_path: Path) -> None:
    manager = CodeWorkspaceManager(make_settings(tmp_path))
    manager.create_workspace("demo", {"app.py": "print('hi')\n"})
    manager.write_file("demo", "tests/test_app.py", "def test_ok():\n    assert True\n")
    assert manager.read_file("demo", "app.py") == "print('hi')\n"
    assert sorted(manager.list_files("demo")) == ["app.py", "tests/test_app.py"]
    with pytest.raises(WorkspaceError):
        manager.create_workspace("demo")


def test_provider_applies_edit_and_runs_real_pytest(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    services = build_services(Settings(offline_mode=True, runtime_dir=tmp_path / "runtime"))
    spec = next(p.spec for p in services.providers.all() if p.tool_id == "code-workspace")
    manager = CodeWorkspaceManager(settings)
    manager.create_workspace(
        "demo",
        {
            "app.py": "def add(a, b):\n    return a - b\n",
            "tests/test_app.py": "from app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
        },
    )
    llm = StubLLM(
        [
            '{"analysis": "add subtracts instead of adding.", "summary": "Fixed add to use +.", '
            '"files": [{"path": "app.py", "content": "def add(a, b):\\n    return a + b\\n"}]}'
        ]
    )
    provider = CodeWorkspaceProvider(spec, settings, Cache(settings.cache_db), manager=manager, llm=llm)
    response = asyncio.run(provider.call({"workspace": "demo", "task": "Fix the bug in app.py and run the tests"}))
    assert response.status == "success", response.error
    assert response.schema_valid, response.schema_errors
    data = response.data
    assert data["files_changed"] == ["app.py"]
    assert data["test_results"]["exit_code"] == 0
    assert data["test_results"]["passed"] == 1
    assert any("test_add" in item for item in data["tests_executed"])
    assert manager.read_file("demo", "app.py").strip().endswith("return a + b")
    assert llm.calls == 1


def test_provider_iterates_after_failing_tests(tmp_path: Path) -> None:
    settings = make_settings(tmp_path, code_max_iterations=2)
    services = build_services(Settings(offline_mode=True, runtime_dir=tmp_path / "runtime"))
    spec = next(p.spec for p in services.providers.all() if p.tool_id == "code-workspace")
    manager = CodeWorkspaceManager(settings)
    manager.create_workspace(
        "loop",
        {"app.py": "def add(a, b):\n    return a - b\n"},
    )
    manager.write_file(
        "loop",
        "tests/test_app.py",
        "from app import add\n\ndef test_add():\n    assert add(2, 3) == 5\n",
    )
    llm = StubLLM(
        [
            '{"analysis": "wrong", "summary": "first try", "files": [{"path": "app.py", "content": "def add(a, b):\\n    return a\\n"}]}',
            '{"analysis": "still wrong", "summary": "second try", "files": [{"path": "app.py", "content": "def add(a, b):\\n    return a + b\\n"}]}',
        ]
    )
    provider = CodeWorkspaceProvider(spec, settings, Cache(settings.cache_db), manager=manager, llm=llm)
    response = asyncio.run(provider.call({"workspace": "loop", "task": "Fix add and test in workspace loop"}))
    assert response.status == "success", response.error
    assert response.data["iterations"] == 2
    assert response.data["test_results"]["exit_code"] == 0
    assert llm.calls == 2
    assert "Previous test run" in llm.prompts[1]


def test_provider_refuses_unsafe_edit_path(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    services = build_services(Settings(offline_mode=True, runtime_dir=tmp_path / "runtime"))
    spec = next(p.spec for p in services.providers.all() if p.tool_id == "code-workspace")
    manager = CodeWorkspaceManager(settings)
    manager.create_workspace("safe", {"app.py": "x = 1\n"})
    llm = StubLLM(
        ['{"analysis": "a", "summary": "s", "files": [{"path": "../evil.py", "content": "x"}]}']
    )
    provider = CodeWorkspaceProvider(spec, settings, Cache(settings.cache_db), manager=manager, llm=llm)
    response = asyncio.run(provider.call({"workspace": "safe", "task": "Fix in workspace safe"}))
    assert response.status == "error"
    assert "No edit could be applied safely" in (response.error or "")
    assert manager.read_file("safe", "app.py") == "x = 1\n"


def test_provider_reports_nothing_done_without_language_model(tmp_path: Path) -> None:
    settings = Settings(offline_mode=True, runtime_dir=tmp_path / "runtime")
    services = build_services(Settings(offline_mode=True, runtime_dir=tmp_path / "runtime"))
    spec = next(p.spec for p in services.providers.all() if p.tool_id == "code-workspace")
    provider = services.providers.by_tool("code-workspace")
    manager = CodeWorkspaceManager(settings)
    manager.create_workspace("demo", {"app.py": "x = 1\n"})
    response = asyncio.run(provider.call({"workspace": "demo", "task": "Fix in workspace demo"}))
    assert response.status == "success"
    assert response.source == "fixture"
    assert response.data["files_changed"] == []
    assert response.data["tests_executed"] == []
    assert "No file was changed" in response.data["summary"]
    assert manager.read_file("demo", "app.py") == "x = 1\n"
    assert provider.spec.capability == "ModifyCodeWorkspace"
    assert spec.id == "code-workspace"


def test_planner_builds_code_goal_only_with_explicit_workspace(tmp_path: Path) -> None:
    services = build_services(Settings(offline_mode=True, runtime_dir=tmp_path / "runtime"))
    planner = services.planner
    goals = planner.deterministic_subgoals("In workspace demo, fix the bug in app.py and run the tests")
    assert len(goals) == 1
    assert goals[0].capability == "ModifyCodeWorkspace"
    assert goals[0].slots["workspace"] == "demo"
    assert planner.deterministic_subgoals("Fix the bug in app.py and run the tests") == []
    # A workspace *tool* request must not be routed to the code workspace.
    assert planner.deterministic_subgoals("Create a workspace tool for currency conversion") == []


def test_router_maps_code_capability_and_passes_prior_context() -> None:
    assert agent_router.specialist_for("ModifyCodeWorkspace") == "code-agent"
    goal = SimpleNamespace(capability="SearchRepositories", description="Find repositories", slots={})
    payload = agent_router.specialist_payload(
        goal,
        "Find repos",
        [],
        prior_results=[
            {"recipient": "research-agent", "capability": "SearchResearchPapers", "answer": "Paper X found."}
        ],
    )
    assert "research-agent" in str(payload.get("context"))
    assert "Paper X found." in str(payload.get("context"))


def test_auditor_reviews_handoffs(services) -> None:
    good = services.auditor.review_handoffs(
        "task",
        [
            {
                "recipient": "research-agent",
                "capability": "SearchResearchPapers",
                "status": "completed",
                "answer": "A useful finding with enough detail to pass the check.",
            }
        ],
    )
    assert good["ok"] is True
    bad = services.auditor.review_handoffs(
        "task",
        [{"recipient": "api-integration-agent", "capability": "SearchRepositories", "status": "completed", "answer": ""}],
    )
    assert bad["ok"] is False
    assert bad["issues"]


def test_code_workspace_api_flow(api) -> None:
    register_workspace_user(api)
    created = api.post(
        "/api/code/workspaces",
        json={"name": "api_demo", "files": {"app.py": "def double(x):\n    return x * 3\n"}},
    )
    assert created.status_code == 200, created.text
    assert created.json()["files"] == ["app.py"]
    listed = api.get("/api/code/workspaces")
    assert listed.status_code == 200
    assert any(item["name"] == "api_demo" for item in listed.json()["workspaces"])
    read = api.get("/api/code/workspaces/api_demo/files/app.py")
    assert read.status_code == 200
    assert "return x * 3" in read.json()["content"]
    written = api.put(
        "/api/code/workspaces/api_demo/files/tests/test_app.py",
        json={"content": "from app import double\n\ndef test_double():\n    assert double(2) == 6\n"},
    )
    assert written.status_code == 200, written.text
    ran = api.post("/api/code/workspaces/api_demo/run")
    assert ran.status_code == 200
    results = ran.json()["test_results"]
    assert results["exit_code"] == 0
    assert results["passed"] == 1
    denied = api.get("/api/code/workspaces/api_demo/files/..%2F..%2Fsecret.txt")
    assert denied.status_code in {404, 422}
