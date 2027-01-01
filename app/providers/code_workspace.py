"""Permission-controlled code workspace provider.

Changes only files inside an explicitly named workspace directory under
``code_workspaces_dir`` and runs only ``pytest`` (no shell, no arbitrary
commands).  The language model proposes a JSON edit plan; every edit is
validated, applied, and verified by a real test run.  Nothing is reported as
changed or tested unless it actually happened.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.config import Settings
from app.core.llm import LLMClient
from app.providers.base import BaseProvider

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,49}$")
ALLOWED_SUFFIXES = {
    ".py", ".txt", ".md", ".json", ".toml", ".cfg", ".ini", ".yml", ".yaml", ".csv",
}
MAX_FILE_BYTES = 64 * 1024
MAX_FILES = 60

SYSTEM_PROMPT = (
    "You are a careful Python software engineer working inside a small workspace. "
    "Use ONLY the files given. Return a JSON object with exactly these keys: "
    '{"analysis": str, "summary": str, "files": [{"path": str, "content": str}]}. '
    '"analysis" explains what is wrong or what you found. "summary" is one short '
    "paragraph describing the change. \"files\" lists every file to write with its "
    "COMPLETE new content (relative path inside the workspace). Only editing "
    "existing files or adding test files is allowed. Do not claim tests passed; "
    "the system runs pytest itself. Return valid JSON only."
)


class WorkspaceError(ValueError):
    """Unsafe or invalid workspace operation."""


def _validate_parts(rel_path: str) -> list[str]:
    raw = str(rel_path or "").strip().replace("\\", "/")
    if not raw or raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise WorkspaceError("File path must be relative to the workspace.")
    parts = [part for part in raw.split("/") if part not in ("", ".")]
    if not parts or any(part == ".." for part in parts):
        raise WorkspaceError("File path must not contain '..'.")
    if any(part.startswith(".") for part in parts):
        raise WorkspaceError("Hidden files are not accessible.")
    if len(parts) > 4 or len(raw) > 160:
        raise WorkspaceError("File path is too deep or too long.")
    suffix = Path(parts[-1]).suffix.lower()
    if suffix not in ALLOWED_SUFFIXES:
        raise WorkspaceError(f"File type {suffix or '(none)'} is not allowed in code workspaces.")
    return parts


class CodeWorkspaceManager:
    """Safe file access and test execution inside named workspaces."""

    def __init__(self, settings: Settings) -> None:
        base = settings.code_workspaces_dir or (settings.runtime_dir / "code_workspaces")
        self.root = Path(base).resolve()
        self.timeout = max(5, int(getattr(settings, "code_test_timeout_seconds", 60) or 60))

    def workspace_dir(self, name: str, must_exist: bool = True) -> Path:
        if not NAME_RE.match(name or ""):
            raise WorkspaceError(
                "Workspace name must be 1-50 letters, digits, '-' or '_' and start with a letter or digit."
            )
        path = (self.root / name).resolve()
        if path.parent != self.root:
            raise WorkspaceError("Workspace path escapes the workspace root.")
        if must_exist and not path.is_dir():
            raise WorkspaceError(
                f"Workspace {name!r} does not exist. Create it first (POST /api/code/workspaces)."
            )
        return path

    # Kept as an alias for callers that use the shorter name.
    _workspace_dir = workspace_dir

    def _safe_file(self, workspace: str, rel_path: str) -> Path:
        parts = _validate_parts(rel_path)
        ws = self.workspace_dir(workspace)
        target = (ws / Path(*parts)).resolve()
        if ws not in target.parents:
            raise WorkspaceError("File path escapes the workspace.")
        return target

    def list_workspaces(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(
            item.name for item in self.root.iterdir()
            if item.is_dir() and NAME_RE.match(item.name) and not item.is_symlink()
        )

    def create_workspace(self, name: str, files: dict[str, str] | None = None) -> dict[str, Any]:
        path = self.workspace_dir(name, must_exist=False)
        if path.exists():
            raise WorkspaceError(f"Workspace {name!r} already exists.")
        seed = files or {}
        if len(seed) > MAX_FILES:
            raise WorkspaceError(f"A workspace can hold at most {MAX_FILES} files.")
        validated: list[tuple[Path, str]] = []
        for rel_path, content in seed.items():
            parts = _validate_parts(rel_path)
            roundtrip = (path / Path(*parts)).resolve()
            if path not in roundtrip.parents:
                raise WorkspaceError(f"Unsafe seed file path: {rel_path!r}")
            if not isinstance(content, str):
                raise WorkspaceError(f"Content for {rel_path} must be text.")
            if len(content.encode("utf-8")) > MAX_FILE_BYTES:
                raise WorkspaceError(f"{rel_path} exceeds the {MAX_FILE_BYTES} byte limit.")
            validated.append((roundtrip, content))
        path.mkdir(parents=True, exist_ok=True)
        for target, content in validated:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
        return {"workspace": name, "files": self.list_files(name)}

    def list_files(self, workspace: str) -> list[str]:
        ws = self.workspace_dir(workspace)
        found: list[str] = []
        for path in sorted(ws.rglob("*")):
            if path.is_symlink() or not path.is_file():
                continue
            rel = path.relative_to(ws).as_posix()
            parts = rel.split("/")
            if any(part.startswith(".") or part == "__pycache__" for part in parts):
                continue
            if path.suffix.lower() not in ALLOWED_SUFFIXES:
                continue
            found.append(rel)
            if len(found) >= MAX_FILES:
                break
        return found

    def read_file(self, workspace: str, rel_path: str) -> str:
        target = self._safe_file(workspace, rel_path)
        if not target.is_file():
            raise WorkspaceError(f"File not found in workspace: {rel_path}")
        data = target.read_bytes()
        if len(data) > MAX_FILE_BYTES:
            raise WorkspaceError(f"{rel_path} exceeds the {MAX_FILE_BYTES} byte limit.")
        return data.decode("utf-8", errors="replace")

    def write_file(self, workspace: str, rel_path: str, content: str) -> None:
        target = self._safe_file(workspace, rel_path)
        if not isinstance(content, str):
            raise WorkspaceError("File content must be text.")
        if len(content.encode("utf-8")) > MAX_FILE_BYTES:
            raise WorkspaceError(f"{rel_path} exceeds the {MAX_FILE_BYTES} byte limit.")
        if not target.exists() and len(self.list_files(workspace)) >= MAX_FILES:
            raise WorkspaceError(f"A workspace can hold at most {MAX_FILES} files.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8", newline="\n")

    def snapshot(self, workspace: str) -> dict[str, str]:
        return {rel: self.read_file(workspace, rel) for rel in self.list_files(workspace)}

    def run_tests(self, workspace: str) -> dict[str, Any]:
        """Run pytest only, without a shell, with a minimal environment."""
        ws = self.workspace_dir(workspace)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HOME": str(ws),
            "TMPDIR": os.environ.get("TMPDIR", "/tmp"),
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            # Make the workspace's own modules importable and keep the host
            # project's packages out of the import path.
            "PYTHONPATH": str(ws),
        }
        # Isolate from any pytest configuration in parent directories (e.g. the
        # host repository's pyproject.toml), so only this workspace is tested.
        # Use a real empty config file (os.devnull/NUL can break pytest on Windows).
        empty_cfg = self.root / "_pytest_empty.ini"
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            if not empty_cfg.exists():
                empty_cfg.write_text("", encoding="utf-8")
        except OSError:
            empty_cfg = Path(os.devnull)
        command = [
            sys.executable, "-m", "pytest", "-q", "-rA", "--tb=short",
            "-p", "no:cacheprovider", "-c", str(empty_cfg), "--rootdir", str(ws), ".",
        ]
        timed_out = False
        try:
            completed = subprocess.run(
                command,
                cwd=str(ws),
                env=env,
                shell=False,
                capture_output=True,
                text=True,
                timeout=self.timeout,
                check=False,
            )
            output = (completed.stdout or "") + (completed.stderr or "")
            exit_code = int(completed.returncode)
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            partial = exc.stdout or ""
            if isinstance(partial, bytes):
                partial = partial.decode("utf-8", errors="replace")
            output = str(partial) + f"\nTest run timed out after {self.timeout}s."
            exit_code = -1
        except OSError as exc:
            output = f"Could not start pytest: {exc}"
            exit_code = -2
        tests: list[dict[str, str]] = []
        for line in output.splitlines():
            match = re.match(r"^(PASSED|FAILED|ERROR)\s+(\S+)", line.strip())
            if match:
                tests.append({"status": match.group(1), "node": match.group(2)})
        passed = sum(1 for item in tests if item["status"] == "PASSED")
        failed = sum(1 for item in tests if item["status"] in {"FAILED", "ERROR"})
        summary_lines = [line.strip() for line in output.splitlines() if line.strip()]
        if exit_code == 5:
            summary = "No pytest tests were collected in this workspace."
        elif timed_out:
            summary = f"Tests timed out after {self.timeout}s."
        elif summary_lines:
            summary = summary_lines[-1][:300]
        else:
            summary = f"pytest exited with code {exit_code}."
        return {
            "exit_code": exit_code,
            "passed": passed,
            "failed": failed,
            "timed_out": timed_out,
            "summary": summary,
            "tests": tests,
            "output": output[-6000:],
        }


def _parse_plan(text: str) -> dict[str, Any] | None:
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(raw[start : end + 1])
        except (ValueError, TypeError):
            return None
    return data if isinstance(data, dict) else None


class CodeWorkspaceProvider(BaseProvider):
    """Analyse, modify and test code only inside an explicitly named workspace."""

    cache_enabled = False

    def __init__(
        self,
        spec,
        settings: Settings,
        cache,
        *,
        manager: CodeWorkspaceManager | None = None,
        llm: Any | None = None,
    ) -> None:
        super().__init__(spec, settings, cache)
        self.manager = manager or CodeWorkspaceManager(settings)
        self._llm = llm

    async def offline(self, params: dict[str, Any]) -> dict[str, Any]:
        """Honest offline fixture: reports that nothing was done.

        In live mode a failed execution must stay a visible error, so no
        fixture is returned as if the run succeeded.
        """
        if not (self.settings.offline_mode or self.offline_forced):
            raise RuntimeError(
                "Code workspace live execution failed; no offline fallback is used in live mode."
            )
        workspace = str(params.get("workspace") or "").strip()
        message = (
            "Code workspace is unavailable in offline mode or without a configured "
            "language model. No file was changed and no test was run."
        )
        return {
            "workspace": workspace or "none",
            "analysis": message,
            "summary": message,
            "files_changed": [],
            "tests_executed": [],
            "test_results": {
                "exit_code": -99,
                "passed": 0,
                "failed": 0,
                "timed_out": False,
                "summary": "Tests were not run.",
                "output": "",
            },
            "iterations": 0,
            "iterations_log": [],
        }

    async def execute(self, params: dict[str, Any]) -> dict[str, Any]:
        workspace = str(params.get("workspace") or "").strip()
        task = str(params.get("task") or "").strip()
        if not workspace or not task:
            raise RuntimeError("Both workspace and task are required for code work.")
        try:
            self.manager.workspace_dir(workspace)
        except WorkspaceError as exc:
            raise RuntimeError(str(exc)) from exc
        llm = self._llm if self._llm is not None else LLMClient(self.settings, self.cache)
        if not getattr(llm, "enabled", False):
            raise RuntimeError(
                "Code workspace needs a configured language-model provider. "
                "No file was changed and no test was run."
            )
        max_iterations = max(1, int(getattr(self.settings, "code_max_iterations", 2) or 2))
        initial = self.manager.snapshot(workspace)
        current = dict(initial)
        last_analysis = ""
        last_summary = ""
        test_result: dict[str, Any] = {
            "exit_code": None,
            "passed": 0,
            "failed": 0,
            "timed_out": False,
            "summary": "Tests were not run because no edit was applied.",
            "tests": [],
            "output": "",
        }
        iterations = 0
        iterations_log: list[dict[str, Any]] = []
        for iteration in range(1, max_iterations + 1):
            files_text = "\n\n".join(
                f"--- {path} ---\n{content}" for path, content in sorted(current.items())
            ) or "(the workspace has no files)"
            feedback = ""
            if iteration > 1:
                feedback = (
                    "\n\nPrevious test run (fix the failures):\n"
                    + str(test_result.get("output") or "")[-2500:]
                )
            prompt = (
                f"User task: {task}\n\n"
                f"Workspace files:\n{files_text}{feedback}\n\n"
                "Return the JSON edit plan now. Use paths relative to the workspace."
            )
            result = await llm.complete(
                prompt, system=SYSTEM_PROMPT, json_mode=True, temperature=0.0, max_tokens=2400
            )
            if not getattr(result, "ok", False):
                raise RuntimeError(
                    "Language model did not return an edit plan: "
                    + str(getattr(result, "error", None) or "empty response")
                )
            payload = _parse_plan(str(getattr(result, "text", "") or ""))
            if payload is None:
                raise RuntimeError("Language model returned invalid JSON; no file was changed.")
            iterations = iteration
            last_analysis = str(payload.get("analysis") or last_analysis or "").strip()
            last_summary = str(payload.get("summary") or last_summary or "").strip()
            edits = payload.get("files") if isinstance(payload.get("files"), list) else []
            applied: list[str] = []
            rejected: list[str] = []
            for edit in edits:
                if not isinstance(edit, dict):
                    continue
                path = str(edit.get("path") or "")
                content = edit.get("content")
                if not isinstance(content, str):
                    rejected.append(f"{path or '(no path)'}: content must be text")
                    continue
                try:
                    self.manager.write_file(workspace, path, content)
                    applied.append(path)
                except WorkspaceError as exc:
                    rejected.append(f"{path or '(no path)'}: {exc}")
            if not edits:
                # The model made no change; do not pretend tests verified a fix.
                break
            if not applied and rejected:
                raise RuntimeError("No edit could be applied safely: " + "; ".join(rejected[:5]))
            after = self.manager.snapshot(workspace)
            if after == current:
                # Nothing actually changed; testing would not verify a change.
                break
            test_result = self.manager.run_tests(workspace)
            iterations_log.append(
                {
                    "iteration": iteration,
                    "files_written": applied,
                    "rejected": rejected,
                    "exit_code": test_result["exit_code"],
                    "passed": test_result["passed"],
                    "failed": test_result["failed"],
                }
            )
            current = after
            if test_result["exit_code"] == 0:
                break
            if test_result["exit_code"] == 5 or test_result["timed_out"]:
                # No tests exist or the run timed out: another edit cannot help.
                break
        final = self.manager.snapshot(workspace)
        files_changed = sorted(
            path for path in set(initial) | set(final) if initial.get(path) != final.get(path)
        )
        tests_executed: list[str] = []
        if iterations_log:
            tests_executed = [
                f"{item['status']} {item['node']}" for item in test_result.get("tests", [])
            ]
            if not tests_executed and test_result.get("exit_code") not in (None, 5):
                label = "timed out" if test_result.get("timed_out") else f"exit {test_result.get('exit_code')}"
                tests_executed = [f"python -m pytest ({label})"]
        summary_parts = []
        if last_summary:
            summary_parts.append(last_summary)
        summary_parts.append(
            "Files changed: " + (", ".join(files_changed) if files_changed else "none") + "."
        )
        if iterations_log:
            summary_parts.append(
                f"Tests: exit {test_result.get('exit_code')}, "
                f"{test_result.get('passed', 0)} passed, {test_result.get('failed', 0)} failed."
            )
        else:
            summary_parts.append(f"Tests: none run ({test_result.get('summary')}).")
        return {
            "workspace": workspace,
            "analysis": last_analysis or "No code analysis was returned by the model.",
            "summary": " ".join(summary_parts),
            "files_changed": files_changed,
            "tests_executed": tests_executed,
            "test_results": {
                "exit_code": int(test_result.get("exit_code") if test_result.get("exit_code") is not None else -99),
                "passed": int(test_result.get("passed", 0)),
                "failed": int(test_result.get("failed", 0)),
                "timed_out": bool(test_result.get("timed_out", False)),
                "summary": str(test_result.get("summary") or ""),
                "output": str(test_result.get("output") or "")[-4000:],
            },
            "iterations": iterations,
            "iterations_log": iterations_log,
        }
