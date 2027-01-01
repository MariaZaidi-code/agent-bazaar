from __future__ import annotations

import asyncio
import csv
import hashlib
import hmac
import hmac as _hmac
import io
import json
import logging
import re
import secrets
import sqlite3
import time
from contextlib import asynccontextmanager, suppress
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import unquote

import httpx
from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field, field_validator
from starlette.concurrency import run_in_threadpool

from app import __version__
from app.config import BASE_DIR, Settings
from app.core.events import reset_current_workspace, set_current_workspace
from starlette.responses import StreamingResponse
from app.core.observability import RequestMetrics
from app.core.versioning import build_version_manifest
from app.discovery.api import register_discovery_routes
from app.enhancements import (
    build_task_insights,
    compare_runs,
    repair_request,
    workflow_graph_from_result,
)
from app.platform import (
    GUEST_COOKIE,
    SESSION_COOKIE,
    SESSION_DAYS,
    WORKSPACE_COOKIE,
    RateLimiter,
    analytics_payload,
    pdf_document,
    task_summary,
    tool_preview_svg,
)
from app.public_workflows import list_public_workflows
from app.schemas import (
    CorrectionRequest,
    ExternalAgentMessage,
    ExternalAgentRegister,
    HealthResponse,
    ListingIngestRequest,
    SkillCreate,
    SkillCreateAgent,
    SkillInstall,
    SkillToggle,
    SkillUpdate,
    SkillVersionCreate,
    TaskResult,
    new_id,
)
from app.services import AppServices, build_services
from app.workflow_nodes import CONDITION_OPERATORS, NODE_TYPES

WEB_DIR = Path(__file__).resolve().parent / "web"
STATIC_DIR = WEB_DIR / "static"
ASSET_VERSION = str(
    int(
        max(
            (
                path.stat().st_mtime
                for path in tuple(
                    STATIC_DIR / name for name in ("styles.css", "premium.css", "platform.css", "app.js", "platform.js")
                ) + tuple(
                    STATIC_DIR / "agentbazaar" / name
                    for name in ("styles.css", "design.css", "pages.css", "fx.css", "fx.js", "enhance.css", "enhance.js", "app.js", "immersive3d.js", "immersive3d.css")
                )
                if path.exists()
            ),
            default=0,
        )
    )
)
templates = Jinja2Templates(directory=str(WEB_DIR / "templates"))
request_logger = logging.getLogger("agent_bazaar.http")


class TaskInput(BaseModel):
    task: str = Field(min_length=3, max_length=1500)
    document_id: str | None = Field(default=None, min_length=1, max_length=80)
    document_ids: list[str] = Field(default_factory=list, max_length=20)
    reasoning_mode: Literal["none", "llm", "hybrid"] | None = None
    reasoning_pattern: Literal["zero_shot", "one_shot", "few_shot", "react", "cot", "tot", "chain-of-thought", "tree-of-thoughts", "tree-of-thought", "one-shot", "few-shot", "zero-shot"] | None = None
    follow_up_task_id: str | None = Field(default=None, min_length=1, max_length=80)


class TaskCompareInput(BaseModel):
    task: str = Field(min_length=3, max_length=1500)
    modes: list[Literal["none", "llm", "hybrid"]] = Field(default_factory=lambda: ["hybrid", "none"], max_length=2)


class FailNextInput(BaseModel):
    times: int = Field(default=1, ge=1, le=10)


class AuthInput(BaseModel):
    email: str = Field(min_length=3, max_length=200)
    password: str = Field(min_length=8, max_length=200)
    display_name: str = Field(default="", max_length=80)
    workspace_name: str = Field(default="", max_length=80)


class FavoriteInput(BaseModel):
    tool_id: str = Field(min_length=1, max_length=120)
    note: str = Field(default="", max_length=500)
    tags: str = Field(default="", max_length=200)


class SavedTaskInput(BaseModel):
    task_id: str = Field(min_length=1, max_length=120)
    title: str = Field(default="", max_length=300)


class TaskFeedbackInput(BaseModel):
    useful: bool


class DocumentTagsInput(BaseModel):
    tags: list[str] = Field(default_factory=list)


class WorkflowInput(BaseModel):
    name: str = Field(default="Saved workflow", max_length=120)
    task: str = Field(default="", max_length=1500)
    document_id: str | None = Field(default=None, max_length=80)
    plan: dict[str, Any] = Field(default_factory=dict)
    steps: list[dict[str, Any]] = Field(default_factory=list)


class SettingsInput(BaseModel):
    theme: str | None = None
    offline_mode: bool | None = None
    notifications: bool | None = None
    email_notifications: bool | None = None
    high_contrast: bool | None = None
    workspace_id: str | None = None


class WorkspaceInput(BaseModel):
    name: str = Field(min_length=1, max_length=80)


class WebhookInput(BaseModel):
    url: str = Field(min_length=8, max_length=500)
    event: str = Field(default="task.completed", max_length=80)
    events: list[str] = Field(default_factory=list)
    secret: str = Field(default="", max_length=200)

    @field_validator("url")
    @classmethod
    def validate_url(cls, value: str) -> str:
        if not value.startswith(("http://", "https://")):
            raise ValueError("url must be http(s)")
        return value


class JobInput(BaseModel):
    kind: Literal["export_graph", "export_graph_jsonld", "reset_demo"]


class ScheduleInput(BaseModel):
    task: str = Field(min_length=3, max_length=1500)
    cadence: str = Field(default="daily", max_length=20)
    workflow_id: str = Field(default="", max_length=80)


class OverrideInput(BaseModel):
    tool_id: str = Field(min_length=1, max_length=120)
    field_name: str = Field(min_length=1, max_length=80)
    value: str = Field(default="", max_length=500)


class ApiKeyInput(BaseModel):
    provider: str = Field(min_length=1, max_length=80)
    key: str = Field(min_length=1, max_length=500)


class FavoriteTagsInput(BaseModel):
    note: str = Field(default="", max_length=500)
    tags: str = Field(default="", max_length=200)


class NotificationReadInput(BaseModel):
    ids: list[int] = Field(default_factory=list)


class FlagInput(BaseModel):
    enabled: bool = False


class DiscoveryAddInput(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    base_url: str = Field(min_length=1, max_length=500)
    path: str = Field(default="", max_length=200)
    params: list[str] = Field(default_factory=list)
    capability: str = Field(default="GenericLookup", max_length=80)


def _export_task(result: TaskResult, fmt: str) -> tuple[bytes, str, str]:
    data = result.model_dump(mode="json")
    stem = f"agent-bazaar-{result.task_id}"
    if fmt == "pdf":
        lines = [
            f"Task: {result.task}",
            f"Task ID: {result.task_id}",
            f"Status: {result.status}",
            f"Mode: {result.mode}",
            f"Duration: {result.duration_ms:.0f} ms",
            "",
            "Answer",
            result.answer or "(no answer)",
            "",
            "Plan",
        ]
        if result.plan:
            for index, step in enumerate(result.plan.steps, start=1):
                lines.append(f"{index}. {step.tool_name} ({step.capability}) - {step.status}")
                if step.error:
                    lines.append(f"   Error: {step.error}")
        else:
            lines.append("No plan was recorded.")
        if result.warnings:
            lines.extend(["", "Warnings"])
            lines.extend(f"- {warning}" for warning in result.warnings)
        return pdf_document("Agent Bazaar task report", lines), "application/pdf", f"{stem}.pdf"
    if fmt == "csv":
        buffer = io.StringIO()
        writer = csv.DictWriter(
            buffer,
            fieldnames=[
                "record",
                "task_id",
                "task",
                "status",
                "step",
                "tool",
                "capability",
                "step_status",
                "answer",
                "error",
            ],
        )
        writer.writeheader()
        writer.writerow(
            {
                "record": "task",
                "task_id": result.task_id,
                "task": result.task,
                "status": result.status,
                "answer": result.answer,
                "error": result.error or "",
            }
        )
        if result.plan:
            for index, step in enumerate(result.plan.steps, start=1):
                writer.writerow(
                    {
                        "record": "step",
                        "task_id": result.task_id,
                        "step": index,
                        "tool": step.tool_id,
                        "capability": step.capability,
                        "step_status": step.status,
                        "error": step.error or "",
                    }
                )
        return buffer.getvalue().encode("utf-8-sig"), "text/csv; charset=utf-8", f"{stem}.csv"
    if fmt == "md":
        lines = [
            f"# {result.task}",
            "",
            f"- Task ID: `{result.task_id}`",
            f"- Status: **{result.status}**",
            f"- Mode: {result.mode}",
            f"- Duration: {result.duration_ms:.0f} ms",
            "",
            "## Answer",
            "",
            result.answer or "_No answer was recorded._",
            "",
            "## Plan",
            "",
        ]
        if result.plan:
            lines.append("| # | Tool | Capability | Status |")
            lines.append("| --- | --- | --- | --- |")
            for index, step in enumerate(result.plan.steps, start=1):
                lines.append(f"| {index} | {step.tool_name} | {step.capability} | {step.status} |")
        else:
            lines.append("_No plan was recorded._")
        if result.warnings:
            lines.extend(["", "## Warnings", ""])
            lines.extend(f"- {warning}" for warning in result.warnings)
        return (
            ("\n".join(lines) + "\n").encode("utf-8"),
            "text/markdown; charset=utf-8",
            f"{stem}.md",
        )
    payload = json.dumps(data, indent=2, default=str).encode("utf-8")
    return payload, "application/json", f"{stem}.json"




async def _deliver_webhooks(hooks: list[dict[str, Any]], event: str, payload: dict[str, Any]) -> None:
    body = {"event": event, "data": payload}
    raw = json.dumps(body).encode("utf-8")
    async with httpx.AsyncClient(timeout=5.0) as client:
        for hook in hooks:
            if str(hook.get("event") or "task.completed") not in {event, "*"}:
                continue
            headers = {}
            secret = str(hook.get("secret") or "")
            if secret:
                sig = _hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()
                headers["X-Agent-Bazaar-Signature"] = sig
            try:
                await client.post(
                    str(hook["url"]), content=raw, headers={"Content-Type": "application/json", **headers}
                )
            except httpx.HTTPError:
                continue


async def _execute_workflow_run(
    state: AppServices,
    workflow_id: str,
    user_id: str,
    workspace_id: str,
    task: str,
    validator: Any = None,
) -> dict[str, Any]:
    """Synchronous DAG execution shared by scheduled workflow-bound runs.

    Mirrors POST /api/workflows/{id}/runs: validate, start a persisted run,
    execute via the LangGraph engine, finish + audit. Raises ValueError with
    joined validation errors when the workflow is not ready to run.
    """
    workflow = state.platform.workflow_graph(workflow_id, None, user_id, workspace_id)
    if not workflow:
        raise ValueError("Workflow not found")
    if validator is None:
        raise ValueError("Workflow validator unavailable")
    ordered, errors = validator(
        workflow["graph"], state.platform, workspace_id, user_id, state.graph
    )
    if errors:
        raise ValueError("; ".join(str(item) for item in errors))
    platform = state.platform
    workflow_run_id = platform.start_workflow_run(
        workflow_id, workflow["version_id"], user_id, workspace_id, task
    )
    from app.workflow_langgraph import run_workflow_graph as run_dag

    run_started_ms = time.perf_counter()
    workspace_token = set_current_workspace(workspace_id)
    try:
        steps, outputs, status = await run_dag(
            state,
            ordered=ordered,
            task=task,
            outputs={},
            workspace_id=workspace_id,
            user_id=user_id,
            events=getattr(state, "events", None),
            run_id=workflow_run_id,
        )
    finally:
        reset_current_workspace(workspace_token)
    result_payload = {
        "steps": steps,
        "outputs": outputs,
        "total_duration_ms": int((time.perf_counter() - run_started_ms) * 1000),
    }
    platform.finish_workflow_run(workflow_run_id, workspace_id, status, result_payload)
    platform.audit(user_id, workspace_id, "workflow.run", workflow_run_id)
    return {"workflow_run_id": workflow_run_id, "status": str(status)}


async def _execute_schedule(state: AppServices, schedule: dict[str, Any], validator: Any = None) -> dict[str, Any]:
    workflow_id = str(schedule.get("workflow_id") or "")
    if workflow_id:
        outcome = await _execute_workflow_run(
            state,
            workflow_id,
            str(schedule.get("user_id") or ""),
            str(schedule.get("workspace_id") or ""),
            str(schedule["task"]),
            validator=validator,
        )
        run_ref = outcome["workflow_run_id"]
        status_text = outcome["status"]
    else:
        result = await state.client.run(str(schedule["task"]))
        run_ref = result.task_id
        status_text = result.status.value
        user_id = str(schedule.get("user_id") or "")
        workspace_id = str(schedule.get("workspace_id") or "")
        if user_id and workspace_id:
            state.traces.set_owner(result.task_id, user_id, workspace_id)
    user_id = str(schedule.get("user_id") or "")
    workspace_id = str(schedule.get("workspace_id") or "")
    state.platform.record_schedule_outcome(str(schedule["schedule_id"]), str(schedule["cadence"]), status_text, run_ref)
    if user_id and state.platform.settings(user_id).get("notifications", True):
        state.platform.notify(
            user_id,
            workspace_id,
            "Scheduled task finished",
            f"{str(schedule['task'])[:90]} finished with status {status_text}.",
            "schedule",
        )
    hooks = state.platform.webhooks(user_id, workspace_id) if user_id else []
    if hooks:
        await _deliver_webhooks(
            hooks,
            "schedule.completed" if status_text == "completed" else "schedule.failed",
            {
                "schedule_id": schedule["schedule_id"],
                "task_id": run_ref,
                "workflow_id": workflow_id or None,
                "task": schedule["task"],
                "status": status_text,
            },
        )
    return {"schedule_id": schedule["schedule_id"], "task_id": run_ref, "status": status_text}


async def _run_due_schedules(application: FastAPI, limit: int = 5) -> list[dict[str, Any]]:
    state: AppServices = application.state.services
    results: list[dict[str, Any]] = []
    for schedule in state.platform.due_schedules()[:limit]:
        try:
            outcome = await _execute_schedule(
                state, schedule, validator=getattr(application.state, "workflow_validator", None)
            )
        except Exception as exc:
            try:
                state.platform.record_schedule_outcome(
                    str(schedule["schedule_id"]), str(schedule.get("cadence") or "daily"),
                    "failed", "", f"{type(exc).__name__}: {exc}",
                )
            except Exception:  # noqa: BLE001 - history must never break the loop
                pass
            continue
        results.append({"schedule_id": outcome["schedule_id"], "task_id": outcome["task_id"]})
    return results


async def _scheduler_loop(application: FastAPI) -> None:
    interval = max(5, int(application.state.services.settings.schedule_poll_seconds))
    try:
        while True:
            await asyncio.sleep(interval)
            try:
                await _run_due_schedules(application)
            except Exception:
                continue
    except asyncio.CancelledError:
        return


def create_app(settings: Settings | None = None) -> FastAPI:
    resolved_settings = settings or Settings()

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        services = build_services(resolved_settings)
        application.state.services = services
        application.state.settings = services.settings
        # Safe startup check: runs a real auth probe when an LLM is configured
        # and logs only the status label (never the key).
        try:
            import logging as _startup_logging

            startup_llm = await services.llm.probe()
            _startup_logging.getLogger(__name__).info(
                "LLM startup check: provider=%s model=%s status=%s",
                startup_llm.get("provider"),
                startup_llm.get("model"),
                startup_llm.get("status"),
            )
        except Exception:  # noqa: BLE001 - startup must survive a probe failure
            pass
        application.state.ontology_governance = services.ontology_governance
        application.state.started_at = time.time()
        if services.scheduler is not None:
            services.scheduler.start()
        scheduler_task = None
        if services.settings.scheduler_enabled:
            scheduler_task = asyncio.create_task(_scheduler_loop(application))
        try:
            await services.start_mcp()
        except Exception:
            pass
        # Register discovery API routes with access to staging registry
        register_discovery_routes(
            application,
            services.discovery,
            mapper=getattr(services.mapper, "mapper", None) or getattr(services.mapper, "_mapper", None),
            store=getattr(services.knowledge, "store", None),
            retriever=services.retriever,
            auditor=services.auditor,
            provider_registry=services.providers,
            settings=services.settings,
        )
        # Phase 9: HTTP + JSON-RPC A2A transport (no KG writes; no admin exposure)
        from app.routers.a2a import register_a2a_routes

        register_a2a_routes(application)

        # Course-alignment routes (ABM simulation, evaluation experiments)
        try:
            from app.routers.course_alignment import register_course_routes
            register_course_routes(application, services, session_context, new_id)
        except Exception:
            import logging
            logging.getLogger(__name__).exception("Course alignment routes failed to register")

        # Official A2A Python SDK mount (adapter over the same Broker; the
        # legacy Phase-9 transport above remains the compatibility surface).
        try:
            from app.a2a.sdk_server import mount_a2a_sdk_routes

            mount_a2a_sdk_routes(application)
        except Exception:  # noqa: BLE001 - legacy transport must survive an SDK mount failure
            import logging

            logging.getLogger(__name__).exception(
                "A2A SDK mount failed; legacy hand-rolled transport remains active"
            )
        # Phase 11: read-only ontology provenance view (no KG writes, no secrets)
        from app.routers.ontology_governance import register_ontology_routes

        register_ontology_routes(application)
        # Gateway Protocol v1: WebSocket workers, delegation, messaging, memory, SSE events
        from app.gateway.store import GatewayHub, GatewayStore
        from app.routers.gateway import register_gateway_routes

        gateway_store = GatewayStore(services.settings.runtime_dir / "gateway.db")
        gateway_hub = GatewayHub(gateway_store)
        application.state.gateway_store = gateway_store
        application.state.gateway_hub = gateway_hub
        register_gateway_routes(application, gateway_store, gateway_hub)
        try:
            yield
        finally:
            if scheduler_task is not None:
                scheduler_task.cancel()
                with suppress(asyncio.CancelledError):
                    await scheduler_task
            if services.scheduler is not None:
                services.scheduler.stop()
            if services.mcp is not None:
                try:
                    await services.mcp.stop_all()
                except Exception:
                    pass
            services.shutdown()

    if resolved_settings.sentry_dsn:
        try:
            import sentry_sdk

            sentry_sdk.init(dsn=resolved_settings.sentry_dsn, traces_sample_rate=0.1)
        except Exception:
            pass
    if resolved_settings.otel_enabled:
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

        except Exception:
            pass
    application = FastAPI(
        title="Agent Bazaar",
        version=__version__,
        description="Ontology- and knowledge-graph-driven agent marketplace.",
        docs_url="/api/docs",
        redoc_url="/api/redoc",
        openapi_url="/api/openapi.json",
        lifespan=lifespan,
    )

    if resolved_settings.otel_enabled:
        try:
            from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

            FastAPIInstrumentor.instrument_app(application)
        except Exception:
            pass
    application.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")
    application.state.metrics = RequestMetrics()
    application.state.settings = settings

    # Register discovery API routes (injected after lifespan for access to services)
    # Routes are registered in the lifespan after services are built

    @application.get("/manifest.webmanifest")
    async def web_manifest() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "manifest.webmanifest",
            media_type="application/manifest+json",
        )

    @application.get("/sw.js")
    async def service_worker() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "sw.js",
            media_type="application/javascript",
            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
        )

    @application.get("/offline")
    async def offline_page() -> FileResponse:
        return FileResponse(STATIC_DIR / "offline.html", media_type="text/html")

    @application.middleware("http")
    async def platform_guard(request: Request, call_next):
        started = time.perf_counter()
        correlation_id = request.headers.get("X-Correlation-ID") or new_id("req")
        request.state.correlation_id = correlation_id
        guest_token = request.cookies.get(GUEST_COOKIE)
        request.state.guest_token = guest_token or secrets.token_urlsafe(32)
        request.state.issue_guest_cookie = not bool(guest_token)
        if request.url.path.startswith("/api/discovery/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            state = getattr(request.app.state, "services", None)
            user = state.platform.session_user(request.cookies.get(SESSION_COOKIE)) if state else None
            if user is None:
                return JSONResponse(status_code=401, content={"detail": "Sign in to submit or manage API listings."})
            workspace_id = request.cookies.get(WORKSPACE_COOKIE) or state.platform.preferred_workspace(
                str(user["user_id"])
            )
            admin_only = (
                "/run", "/stage", "/verify", "/suspend", "/reactivate", "/reset", "/pipeline/run",
                "/verify-with-auditor", "/scheduler/start", "/scheduler/stop", "/scheduler/run-now", "/import",
            )
            if (
                any(request.url.path.endswith(suffix) for suffix in admin_only)
                or "/map/" in request.url.path
                or "/verify-auditor/" in request.url.path
            ):
                if state.platform.member_role(str(user["user_id"]), workspace_id) != "admin":
                    return JSONResponse(
                        status_code=403, content={"detail": "Workspace admin review is required for this action."}
                    )
        if request.url.path.startswith(("/api/admin/", "/api/demo/")):
            state = getattr(request.app.state, "services", None)
            user = state.platform.session_user(request.cookies.get(SESSION_COOKIE)) if state else None
            if user is None:
                return JSONResponse(status_code=401, content={"detail": "Sign in to use administrator controls."})
            workspace_id = request.cookies.get(WORKSPACE_COOKIE) or state.platform.preferred_workspace(
                str(user["user_id"])
            )
            if state.platform.member_role(str(user["user_id"]), workspace_id) != "admin":
                return JSONResponse(status_code=403, content={"detail": "Workspace administrator access is required."})
        account_data_paths = (
            "/api/favorites",
            "/api/saved-tasks",
            "/api/workflows",
            "/api/workspaces",
            "/api/api-keys",
            "/api/auth/api-keys",
            "/api/webhooks",
            "/api/schedules",
            "/api/workspace/import",
            "/api/agents",
            "/api/installations",
        )
        if (
            request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and request.url.path.startswith(account_data_paths)
            and not request.url.path.startswith("/api/webhooks/inbound/")
        ):
            state = getattr(request.app.state, "services", None)
            user = state.platform.session_user(request.cookies.get(SESSION_COOKIE)) if state else None
            if user is None:
                return JSONResponse(status_code=401, content={"detail": "Sign in to save or manage workspace data."})
        # CSRF validation for mutating API requests
        _settings = getattr(request.app.state, "settings", None) or resolved_settings
        csrf_enabled = getattr(_settings, "csrf_enabled", True)
        if (
            csrf_enabled
            and request.url.path.startswith("/api/")
            and request.method in {"POST", "PUT", "PATCH", "DELETE"}
            and request.url.path not in {"/api/auth/login", "/api/auth/register", "/api/auth/signup"}
        ):
            csrf_cookie = request.cookies.get("csrf_token")
            csrf_header = request.headers.get("X-CSRF-Token")
            has_authenticated_session = bool(request.cookies.get(SESSION_COOKIE))
            if has_authenticated_session and (
                not csrf_cookie or not csrf_header or not hmac.compare_digest(csrf_cookie, csrf_header)
            ):
                return JSONResponse(status_code=403, content={"detail": "CSRF token mismatch"})
            limiter = getattr(request.app.state, "rate_limiter", None)
            if limiter is not None:
                host = request.client.host if request.client else "local"
                allowed, retry_after = limiter.check(f"{host}:{request.url.path}")
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        content={
                            "detail": "You are going a little fast. Try again in a moment.",
                            "retry_after": retry_after,
                        },
                        headers={"Retry-After": str(retry_after), "X-Correlation-ID": correlation_id},
                    )
        try:
            response = await call_next(request)
        except Exception:
            duration_ms = (time.perf_counter() - started) * 1000.0
            metrics = getattr(request.app.state, "metrics", None)
            if metrics is not None:
                metrics.record(request.method, request.url.path, 500, duration_ms)
            request_logger.exception(
                json.dumps(
                    {"correlation_id": correlation_id, "method": request.method, "path": request.url.path}
                )
            )
            raise
        duration_ms = (time.perf_counter() - started) * 1000.0
        # issue CSRF cookie if missing
        if "csrf_token" not in request.cookies:
            token = secrets.token_urlsafe(32)
            response.set_cookie("csrf_token", token, samesite="lax", path="/", secure=request.url.scheme == "https")
        if request.state.issue_guest_cookie:
            response.set_cookie(
                GUEST_COOKIE,
                request.state.guest_token,
                max_age=SESSION_DAYS * 24 * 60 * 60,
                httponly=True,
                samesite="lax",
                secure=request.url.scheme == "https",
                path="/",
            )
        metrics = getattr(request.app.state, "metrics", None)
        if metrics is not None:
            metrics.record(request.method, request.url.path, response.status_code, duration_ms)
        response.headers.setdefault("X-Correlation-ID", correlation_id)
        response.headers.setdefault("X-Response-Time-Ms", f"{duration_ms:.3f}")
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
        if getattr(_settings, "session_cookie_secure", True):
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; "
            "style-src 'self'; img-src 'self' data: https:; "
            "font-src 'self' data:; connect-src 'self'; worker-src 'self'; "
            "manifest-src 'self'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'",
        )
        request_logger.info(
            json.dumps(
                {
                    "correlation_id": correlation_id,
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "duration_ms": round(duration_ms, 3),
                }
            )
        )
        return response

    def services(request: Request) -> AppServices:
        return request.app.state.services

    def session_context(request: Request) -> tuple[dict[str, Any], str, bool]:
        state = services(request)
        token = request.cookies.get(SESSION_COOKIE)
        user = state.platform.session_user(token)
        authenticated = user is not None
        if user is None:
            guest_token = str(getattr(request.state, "guest_token", "") or request.cookies.get(GUEST_COOKIE) or "")
            guest_id = hashlib.sha256(guest_token.encode("utf-8")).hexdigest()[:32]
            user = {"user_id": f"guest_{guest_id}", "email": "", "display_name": "Guest", "is_admin": False}
        workspace_id = request.cookies.get(WORKSPACE_COOKIE) or (
            state.platform.preferred_workspace(str(user["user_id"])) if authenticated else "ws_demo"
        )
        if state.platform.member_role(str(user["user_id"]), workspace_id) == "viewer":
            workspace_id = state.platform.preferred_workspace(str(user["user_id"]))
        return user, workspace_id, authenticated

    def require_document_owner(store: Any, document_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        document = store.get(document_id)
        if (
            not authenticated
            or document is None
            or document.get("owner_user_id") != str(user["user_id"])
            or document.get("owner_workspace_id") != workspace_id
        ):
            raise HTTPException(status_code=404, detail="Knowledge source not found")
        return document

    def require_admin(user: dict[str, Any], workspace_id: str, state: AppServices) -> None:
        if state.platform.member_role(str(user["user_id"]), workspace_id) != "admin":
            raise HTTPException(status_code=403, detail="Only workspace admins can do that.")

    def attach_session(response: Response, state: AppServices, token: str, request: Request) -> None:
        response.set_cookie(
            SESSION_COOKIE,
            token,
            max_age=SESSION_DAYS * 24 * 60 * 60,
            httponly=True,
            samesite="lax",
            secure=state.settings.session_cookie_secure and request.url.scheme == "https",
            path="/",
        )
        if "csrf_token" not in request.cookies:
            response.set_cookie(
                "csrf_token",
                secrets.token_urlsafe(32),
                samesite="lax",
                path="/",
                secure=state.settings.session_cookie_secure and request.url.scheme == "https",
            )

    def render_page(request: Request, page: str, title: str, active: str | None = None) -> HTMLResponse:
        user, workspace_id, authenticated = session_context(request)
        state = services(request)
        response = templates.TemplateResponse(
            request=request,
            name="index.html",
            context={
                "version": __version__,
                "asset_version": ASSET_VERSION,
                "page": page,
                "active": active or page,
                "page_title": title,
                "user": user,
                "workspace": state.platform.workspace(workspace_id),
                "workspaces": state.platform.workspaces(str(user["user_id"])),
                "authenticated": authenticated,
            },
        )
        response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    @application.get("/ontology", response_class=HTMLResponse)
    async def ontology_page(request: Request) -> HTMLResponse:
        return render_page(request, "ontology", "Ontology explorer")

    @application.get("/ontology-governance", response_class=HTMLResponse)
    async def ontology_governance_page(request: Request) -> HTMLResponse:
        return render_page(request, "ontology-governance", "Ontology governance")

    @application.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return render_page(request, "dashboard", "Ask anything")

    @application.get("/dashboard", response_class=HTMLResponse)
    async def dashboard(request: Request) -> HTMLResponse:
        return render_page(request, "dashboard", "Ask anything")

    @application.get("/tasks", response_class=HTMLResponse)
    async def tasks_page(request: Request) -> HTMLResponse:
        return render_page(request, "tasks", "Task workspace")

    @application.get("/marketplace", response_class=HTMLResponse)
    async def marketplace(request: Request) -> HTMLResponse:
        return render_page(request, "marketplace", "API catalogue")

    @application.get("/agent-marketplace", response_class=HTMLResponse)
    async def agent_marketplace_page(request: Request) -> HTMLResponse:
        return render_page(request, "agent-marketplace", "Agent marketplace")

    @application.get("/agent-marketplace/compare", response_class=HTMLResponse)
    async def agent_marketplace_compare_page(request: Request) -> HTMLResponse:
        return render_page(request, "agent-marketplace", "Agent marketplace")

    @application.get("/marketplace/compare", response_class=HTMLResponse)
    async def marketplace_compare_page(request: Request) -> HTMLResponse:
        return render_page(request, "agent-marketplace", "Agent marketplace")

    @application.get("/agents", response_class=HTMLResponse)
    async def my_agents_page(request: Request) -> HTMLResponse:
        return render_page(request, "agents", "My agents")

    @application.get("/my-agents", response_class=HTMLResponse)
    async def my_agents_alias_page(request: Request) -> HTMLResponse:
        return render_page(request, "agents", "My agents")

    @application.get("/workflows", response_class=HTMLResponse)
    async def workflows_page(request: Request) -> HTMLResponse:
        return render_page(request, "workflows", "Workflows")

    @application.get("/runs", response_class=HTMLResponse)
    async def execution_center_page(request: Request) -> HTMLResponse:
        return render_page(request, "runs", "Execution center")

    @application.get("/monitor", response_class=HTMLResponse)
    async def monitor(request: Request) -> HTMLResponse:
        return render_page(request, "monitor", "System health")

    @application.get("/library", response_class=HTMLResponse)
    async def library(request: Request) -> HTMLResponse:
        return render_page(request, "library", "Why trust this")

    @application.get("/trust", response_class=HTMLResponse)
    async def trust_alias_page(request: Request) -> HTMLResponse:
        return render_page(request, "library", "Why trust this")

    @application.get("/skills", response_class=HTMLResponse)
    async def skills_page(request: Request) -> HTMLResponse:
        return render_page(request, "skills", "Skills marketplace")

    @application.get("/documents", response_class=HTMLResponse)
    async def documents(request: Request) -> HTMLResponse:
        return render_page(request, "documents", "Your files")

    @application.get("/code-workspace", response_class=HTMLResponse)
    async def code_workspace_page(request: Request) -> HTMLResponse:
        return render_page(request, "code-workspace", "Code workspace")

    @application.get("/docs", response_class=HTMLResponse)
    async def documentation(request: Request) -> HTMLResponse:
        return render_page(request, "docs", "Documentation")

    @application.get("/help", response_class=HTMLResponse)
    async def help_page(request: Request) -> HTMLResponse:
        return render_page(request, "help", "Help")

    @application.get("/settings", response_class=HTMLResponse)
    async def settings_page(request: Request) -> HTMLResponse:
        return render_page(request, "settings", "Settings")

    @application.get("/analytics", response_class=HTMLResponse)
    async def analytics_page(request: Request) -> HTMLResponse:
        return render_page(request, "analytics", "Usage analytics")

    @application.get("/admin", response_class=HTMLResponse)
    async def admin_page(request: Request) -> HTMLResponse:
        return render_page(request, "admin", "Admin controls")

    @application.get("/external-registries", response_class=HTMLResponse)
    async def external_registries_page(request: Request) -> HTMLResponse:
        return render_page(request, "external-registries", "External registries")

    @application.get("/registries", response_class=HTMLResponse)
    async def registries_alias_page(request: Request) -> HTMLResponse:
        """Typed-URL alias for /external-registries (defect R-04).

        Navigation keeps the canonical address; a manually typed /registries
        must render the same shell instead of a raw 404 JSON.
        """
        return render_page(request, "external-registries", "External registries")

    @application.get("/approvals", response_class=HTMLResponse)
    async def approvals_page(request: Request) -> HTMLResponse:
        return render_page(request, "approvals", "Human approvals")

    @application.get("/knowledge-graph", response_class=HTMLResponse)
    async def knowledge_graph_page(request: Request) -> HTMLResponse:
        return render_page(request, "knowledge-graph", "Knowledge graph")

    @application.get("/evaluations", response_class=HTMLResponse)
    async def evaluations_page(request: Request) -> HTMLResponse:
        return render_page(request, "evaluations", "Evaluations")

    @application.get("/audit", response_class=HTMLResponse)
    async def audit_page(request: Request) -> HTMLResponse:
        return render_page(request, "audit", "Audit logs")

    @application.get("/providers", response_class=HTMLResponse)
    async def providers_page(request: Request) -> HTMLResponse:
        return render_page(request, "providers", "Provider marketplace")

    @application.get("/providers/{tool_id}", response_class=HTMLResponse)
    async def provider_detail_page(tool_id: str, request: Request) -> HTMLResponse:
        return render_page(request, "provider-detail", "Provider details")

    @application.get("/agents/{agent_id}", response_class=HTMLResponse)
    async def agent_detail_page(agent_id: str, request: Request) -> HTMLResponse:
        return render_page(request, "agent-detail", "Agent details")

    @application.get("/executions", response_class=HTMLResponse)
    async def executions_page(request: Request) -> HTMLResponse:
        return render_page(request, "executions", "Execution center")

    @application.get("/executions/{task_id}", response_class=HTMLResponse)
    async def execution_detail_page(task_id: str, request: Request) -> HTMLResponse:
        return render_page(request, "execution-detail", "Execution details")

    @application.get("/workflow-runs", response_class=HTMLResponse)
    async def workflow_runs_page(request: Request) -> HTMLResponse:
        return render_page(request, "workflow-runs", "Workflow runs")

    @application.get("/workflow-runs/{run_id}", response_class=HTMLResponse)
    async def workflow_run_detail_page(run_id: str, request: Request) -> HTMLResponse:
        return render_page(request, "workflow-run-detail", "Workflow run details")

    @application.get("/schedules", response_class=HTMLResponse)
    async def schedules_page(request: Request) -> HTMLResponse:
        return render_page(request, "schedules", "Schedules")

    @application.get("/api-keys", response_class=HTMLResponse)
    async def api_keys_page(request: Request) -> HTMLResponse:
        return render_page(request, "api-keys", "API keys")

    @application.get("/monitoring", response_class=HTMLResponse)
    async def monitoring_page(request: Request) -> HTMLResponse:
        return render_page(request, "monitoring", "Monitoring")

    @application.get("/rag", response_class=HTMLResponse)
    async def rag_page(request: Request) -> HTMLResponse:
        return render_page(request, "rag", "RAG workspace")

    @application.get("/provider-catalog", response_class=HTMLResponse)
    async def provider_catalog_page(request: Request) -> HTMLResponse:
        return render_page(request, "provider-catalog", "Provider catalog")

    @application.get("/tool-catalog", response_class=HTMLResponse)
    async def tool_catalog_page(request: Request) -> HTMLResponse:
        return render_page(request, "tool-catalog", "Tool catalog")

    @application.get("/collaboration", response_class=HTMLResponse)
    async def collaboration_page(request: Request) -> HTMLResponse:
        return render_page(request, "collaboration", "Collaboration center")

    @application.get("/share/{token}", response_class=HTMLResponse)
    async def shared_page(token: str, request: Request) -> HTMLResponse:
        state = services(request)
        task_id = state.platform.shared_task(token)
        if task_id is None:
            raise HTTPException(status_code=404, detail="This share link is no longer available")
        result = state.traces.get_result(task_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Shared task not found")
        response = templates.TemplateResponse(
            request=request,
            name="share.html",
            context={
                "version": __version__,
                "asset_version": ASSET_VERSION,
                "result": result,
            },
        )
        response.headers["Cache-Control"] = "no-store, max-age=0"
        return response

    @application.get("/favicon.ico")
    async def favicon() -> Response:
        return Response(status_code=204)

    def auth_payload(request: Request, user: dict[str, Any], workspace_id: str) -> dict[str, Any]:
        state = services(request)
        return {
            "authenticated": request.cookies.get(SESSION_COOKIE) is not None
            and state.platform.session_user(request.cookies.get(SESSION_COOKIE)) is not None,
            "user": {**user, "id": user.get("user_id", user.get("id"))},
            "workspace": state.platform.workspace(workspace_id),
            "workspaces": state.platform.workspaces(str(user["user_id"])),
            "settings": state.platform.settings(str(user["user_id"])),
        }

    @application.get("/api/auth/me")
    async def auth_me(request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        payload = auth_payload(request, user, workspace_id)
        payload["authenticated"] = authenticated
        if not authenticated:
            payload["user"] = None
        return payload

    @application.post("/api/auth/register")
    async def auth_register(payload: AuthInput, request: Request, response: Response) -> dict[str, Any]:
        state = services(request)
        try:
            state.platform.create_user(payload.email, payload.password, payload.display_name, payload.workspace_name)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        login_token = state.platform.login(payload.email, payload.password)
        if login_token is None:
            raise HTTPException(status_code=400, detail="Account created, but sign-in failed")
        token, signed_in = login_token
        attach_session(response, state, token, request)
        workspace_id = state.platform.preferred_workspace(str(signed_in["user_id"]))
        response.set_cookie(
            WORKSPACE_COOKIE, workspace_id, max_age=SESSION_DAYS * 24 * 60 * 60, samesite="lax", path="/"
        )
        state.platform.audit(str(signed_in["user_id"]), workspace_id, "account.created", str(signed_in["email"]))
        data = auth_payload(request, signed_in, workspace_id)
        data["authenticated"] = True
        return data

    @application.post("/api/auth/login")
    async def auth_login(payload: AuthInput, request: Request, response: Response) -> dict[str, Any]:
        state = services(request)
        login_token = state.platform.login(payload.email, payload.password)
        if login_token is None:
            raise HTTPException(status_code=401, detail="That email and password do not match")
        token, user = login_token
        attach_session(response, state, token, request)
        workspace_id = state.platform.preferred_workspace(str(user["user_id"]))
        response.set_cookie(
            WORKSPACE_COOKIE, workspace_id, max_age=SESSION_DAYS * 24 * 60 * 60, samesite="lax", path="/"
        )
        state.platform.audit(str(user["user_id"]), workspace_id, "account.signed_in", str(user["email"]))
        data = auth_payload(request, user, workspace_id)
        data["authenticated"] = True
        return data

    @application.post("/api/auth/logout")
    async def auth_logout(request: Request, response: Response) -> dict[str, Any]:
        state = services(request)
        token = request.cookies.get(SESSION_COOKIE)
        user = state.platform.session_user(token)
        if user:
            workspace_id = state.platform.preferred_workspace(str(user["user_id"]))
            state.platform.audit(str(user["user_id"]), workspace_id, "account.signed_out")
        state.platform.logout(token)
        response.delete_cookie(SESSION_COOKIE, path="/")
        response.delete_cookie(WORKSPACE_COOKIE, path="/")
        return {"authenticated": False}

    @application.get("/api/platform/settings")
    async def platform_settings(request: Request) -> dict[str, Any]:
        user, _, _ = session_context(request)
        return services(request).platform.settings(str(user["user_id"]))

    @application.put("/api/platform/settings")
    async def update_platform_settings(payload: SettingsInput, request: Request, response: Response) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        values = payload.model_dump(exclude_none=True)
        updated = state.platform.update_settings(str(user["user_id"]), values)
        if values.get("workspace_id"):
            workspace_id = str(updated["workspace_id"])
            response.set_cookie(
                WORKSPACE_COOKIE,
                workspace_id,
                max_age=SESSION_DAYS * 24 * 60 * 60,
                samesite="lax",
                path="/",
            )
        return {
            "settings": updated,
            "workspace": state.platform.workspace(workspace_id),
            "workspaces": state.platform.workspaces(str(user["user_id"])),
        }

    @application.get("/api/workspaces")
    async def list_workspaces(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        return {
            "workspaces": state.platform.workspaces(str(user["user_id"])),
            "active": state.platform.workspace(workspace_id),
        }

    @application.post("/api/workspaces")
    async def create_workspace(payload: WorkspaceInput, request: Request, response: Response) -> dict[str, Any]:
        user, _, _ = session_context(request)
        state = services(request)
        workspace = state.platform.create_workspace(str(user["user_id"]), payload.name)
        state.platform.update_settings(str(user["user_id"]), {"workspace_id": workspace["workspace_id"]})
        response.set_cookie(
            WORKSPACE_COOKIE,
            str(workspace["workspace_id"]),
            max_age=SESSION_DAYS * 24 * 60 * 60,
            samesite="lax",
            path="/",
        )
        return {
            "workspace": workspace,
            "workspaces": state.platform.workspaces(str(user["user_id"])),
        }

    @application.get("/api/workspaces/{workspace_id}/members")
    async def list_workspace_members(workspace_id: str, request: Request) -> dict[str, Any]:
        user, _ws, authenticated = session_context(request)
        state = services(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view workspace members.")
        if state.platform.member_role(str(user["user_id"]), workspace_id) == "viewer" and not state.platform.workspace(workspace_id):
            raise HTTPException(status_code=404, detail="Workspace not found.")
        members = state.platform.list_members(workspace_id)
        if not any(m["user_id"] == str(user["user_id"]) for m in members):
            raise HTTPException(status_code=403, detail="You are not a member of this workspace.")
        return {"members": members, "my_role": state.platform.member_role(str(user["user_id"]), workspace_id)}

    @application.post("/api/workspaces/{workspace_id}/members")
    async def add_workspace_member(workspace_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, _ws, authenticated = session_context(request)
        state = services(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage members.")
        if state.platform.member_role(str(user["user_id"]), workspace_id) != "admin":
            raise HTTPException(status_code=403, detail="Workspace admins can manage members.")
        try:
            member = state.platform.add_member(
                workspace_id, str(payload.get("email") or ""), str(payload.get("role") or "member"),
                str(user["user_id"]),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"member": member, "members": state.platform.list_members(workspace_id)}

    @application.patch("/api/workspaces/{workspace_id}/members/{member_user_id}")
    async def set_workspace_member_role(workspace_id: str, member_user_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, _ws, authenticated = session_context(request)
        state = services(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage members.")
        if state.platform.member_role(str(user["user_id"]), workspace_id) != "admin":
            raise HTTPException(status_code=403, detail="Workspace admins can manage members.")
        try:
            member = state.platform.set_member_role(
                workspace_id, member_user_id, str(payload.get("role") or "member"), str(user["user_id"])
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"member": member, "members": state.platform.list_members(workspace_id)}

    @application.delete("/api/workspaces/{workspace_id}/members/{member_user_id}")
    async def remove_workspace_member(workspace_id: str, member_user_id: str, request: Request) -> dict[str, Any]:
        user, _ws, authenticated = session_context(request)
        state = services(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage members.")
        if state.platform.member_role(str(user["user_id"]), workspace_id) != "admin":
            raise HTTPException(status_code=403, detail="Workspace admins can manage members.")
        try:
            removed = state.platform.remove_member(workspace_id, member_user_id, str(user["user_id"]))
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not removed:
            raise HTTPException(status_code=404, detail="Member not found.")
        return {"removed": True, "members": state.platform.list_members(workspace_id)}

    @application.get("/api/favorites")
    async def list_favorites(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        return {"favorites": services(request).platform.favorites(str(user["user_id"]), workspace_id)}

    @application.post("/api/favorites")
    async def save_favorite(payload: FavoriteInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        if state.graph.get(payload.tool_id) is None:
            raise HTTPException(status_code=404, detail="Tool not found")
        return state.platform.save_favorite(
            str(user["user_id"]), workspace_id, payload.tool_id, payload.note, payload.tags
        )

    @application.put("/api/favorites/{tool_id}")
    async def update_favorite(tool_id: str, payload: FavoriteTagsInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        return services(request).platform.save_favorite(
            str(user["user_id"]), workspace_id, tool_id, payload.note, payload.tags
        )

    @application.delete("/api/favorites/{tool_id}")
    async def delete_favorite(tool_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        removed = services(request).platform.remove_favorite(str(user["user_id"]), workspace_id, tool_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Saved tool not found")
        return {"deleted": True, "tool_id": tool_id}

    @application.get("/api/saved-tasks")
    async def list_saved_tasks(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        return {"saved_tasks": services(request).platform.saved_tasks(str(user["user_id"]), workspace_id)}

    @application.post("/api/saved-tasks")
    async def save_task(payload: SavedTaskInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        result = state.traces.get_result(payload.task_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Task not found")
        title = payload.title.strip() or result.task[:120]
        return state.platform.save_task(str(user["user_id"]), workspace_id, payload.task_id, title)

    @application.delete("/api/saved-tasks/{task_id}")
    async def delete_saved_task(task_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        removed = services(request).platform.remove_saved_task(str(user["user_id"]), workspace_id, task_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Saved task not found")
        return {"deleted": True, "task_id": task_id}

    @application.get("/api/workflows")
    async def list_workflows(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        rows = services(request).platform.workflows(str(user["user_id"]), workspace_id)
        workflows = []
        for row in rows:
            item = dict(row)
            try:
                item["plan"] = json.loads(item.pop("plan_json") or "{}")
            except json.JSONDecodeError:
                item["plan"] = {}
                item.pop("plan_json", None)
            workflows.append(item)
        return {"workflows": workflows}

    @application.post("/api/workflows")
    async def save_workflow(payload: WorkflowInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        plan = payload.plan or ({"steps": payload.steps} if payload.steps else {})
        return services(request).platform.save_workflow(
            str(user["user_id"]),
            workspace_id,
            payload.name,
            payload.task or payload.name,
            payload.document_id,
            plan,
        )

    @application.delete("/api/workflows/{workflow_id}")
    async def delete_workflow(workflow_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        removed = services(request).platform.remove_workflow(str(user["user_id"]), workspace_id, workflow_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Workflow not found")
        return {"deleted": True, "workflow_id": workflow_id}

    def _first_skill_name(agent: dict[str, Any]) -> str:
        """First declared skill name for an external agent, else ``default``."""
        skills = agent.get("skills") or []
        if isinstance(skills, list) and skills and isinstance(skills[0], dict):
            name = str(skills[0].get("name") or "").strip()
            if name:
                return name
        return "default"

    def validate_workflow_graph(
        graph: Any,
        platform: Any,
        workspace_id: str,
        user_id: str = "",
        tool_graph: Any = None,
    ) -> tuple[list[dict[str, Any]], list[str]]:
        errors: list[str] = []
        nodes = graph.get("nodes") if isinstance(graph, dict) else None
        if not isinstance(nodes, list) or not nodes or len(nodes) > 20:
            return [], ["Add between 1 and 20 workflow steps."]
        normalized: list[dict[str, Any]] = []
        ids: set[str] = set()
        for node in nodes:
            if not isinstance(node, dict):
                errors.append("Each step must be an object.")
                continue
            node_id = str(node.get("id", "")).strip()
            installation_id = str(node.get("installation_id", "")).strip()
            dependencies = node.get("depends_on", [])
            if not node_id or node_id in ids:
                errors.append("Every step needs a unique ID.")
                continue
            ids.add(node_id)
            if not isinstance(dependencies, list) or any(not isinstance(dep, str) for dep in dependencies):
                errors.append(f"Step {node_id} has invalid dependencies.")
                dependencies = []
            node_type = str(node.get("type") or "agent").strip() or "agent"
            if node_type not in NODE_TYPES:
                errors.append(f"Step {node_id} has unknown type {node_type!r}.")
            config = node.get("config") if isinstance(node.get("config"), dict) else {}
            if node_type == "agent":
                installed = platform.installation(installation_id, workspace_id)
                if not installed or not installed.get("enabled"):
                    errors.append(f"Step {node_id} must use an installed agent in this workspace.")
            elif node_type in ("tool", "api"):
                tool_id = str(config.get("tool_id") or "").strip()
                if not tool_id:
                    errors.append(f"Step {node_id} must select a tool to run.")
                elif tool_graph is not None and tool_graph.get(tool_id) is None:
                    errors.append(f"Step {node_id} refers to unknown tool {tool_id!r}.")
                if "params" in config and not isinstance(config.get("params"), dict):
                    errors.append(f"Step {node_id} parameters must be an object.")
            elif node_type == "parallel":
                operations = config.get("operations")
                if not isinstance(operations, list) or not operations:
                    errors.append(f"Step {node_id} must list at least one operation to run in parallel.")
                else:
                    for operation in operations:
                        op_tool = str(operation.get("tool_id") or "").strip() if isinstance(operation, dict) else ""
                        if not op_tool:
                            errors.append(f"Step {node_id} has a parallel operation without a tool.")
                            break
                        if tool_graph is not None and tool_graph.get(op_tool) is None:
                            errors.append(f"Step {node_id} refers to unknown tool {op_tool!r}.")
                            break
            elif node_type == "knowledge":
                collection_id = str(config.get("collection_id") or "").strip()
                if collection_id and user_id and platform.collection(collection_id, user_id, workspace_id) is None:
                    errors.append(f"Step {node_id} refers to a knowledge collection that does not exist.")
                try:
                    top_k = int(config.get("top_k") or 5)
                except (TypeError, ValueError):
                    top_k = -1
                if not 1 <= top_k <= 20:
                    errors.append(f"Step {node_id} top_k must be between 1 and 20.")
            elif node_type == "condition":
                operator = str(config.get("operator") or "not_empty")
                if operator not in CONDITION_OPERATORS:
                    errors.append(f"Step {node_id} has unknown condition operator {operator!r}.")
                elif operator in ("contains", "not_contains", "equals", "not_equals") and not str(
                    config.get("value") or ""
                ).strip():
                    errors.append(f"Step {node_id} needs a value for the {operator} condition.")
            tr = node.get("retries", 0)
            try:
                retries = int(tr)
            except (TypeError, ValueError):
                retries = 0
            retries = max(0, min(3, retries))  # bounded retry policy
            # Layout only: a valid {x, y} position round-trips so the visual
            # graph and the stored graph describe the same workflow.
            pos = node.get("position")
            position: dict[str, int] | None = None
            if isinstance(pos, dict):
                try:
                    px, py = float(pos.get("x")), float(pos.get("y"))
                except (TypeError, ValueError):
                    px = py = float("nan")
                if px == px and py == py and -20000 <= px <= 20000 and -20000 <= py <= 20000:
                    position = {"x": int(round(px)), "y": int(round(py))}
            _perms = config.get("permissions") if isinstance(config.get("permissions"), dict) else {}
            _restricted = _perms.get("restricted_tools") if isinstance(_perms, dict) else None
            _auto_approval = bool(_restricted) if isinstance(_restricted, list) and _restricted else False
            entry: dict[str, Any] = {
                "id": node_id,
                "type": node_type,
                "installation_id": installation_id if node_type == "agent" else "",
                "config": config,
                "depends_on": list(dict.fromkeys(dependencies)),
                "retries": retries,
                "require_approval": bool(node.get("require_approval", False)) or _auto_approval,
            }
            if position is not None:
                entry["position"] = position
            normalized.append(entry)
        by_id = {node["id"]: node for node in normalized}
        for node in normalized:
            if node["id"] in node["depends_on"] or any(dep not in by_id for dep in node["depends_on"]):
                errors.append(f"Step {node['id']} refers to a missing or circular dependency.")
        pending = list(normalized)
        done: set[str] = set()
        order: list[dict[str, Any]] = []
        while pending:
            ready = [node for node in pending if set(node["depends_on"]).issubset(done)]
            if not ready:
                errors.append("Workflow steps contain a dependency cycle.")
                break
            for node in ready:
                pending.remove(node)
                done.add(node["id"])
                order.append(node)
        if not errors:
            # Disconnected steps must not silently pass validation: when the
            # graph declares input/output anchors, every step must lie on a
            # path between them (single-node graphs without anchors exempt).
            if any(node["type"] == "output" for node in normalized):
                reachable_to_output: set[str] = set()
                stack = [node["id"] for node in normalized if node["type"] == "output"]
                while stack:
                    current = stack.pop()
                    if current in reachable_to_output or current not in by_id:
                        continue
                    reachable_to_output.add(current)
                    stack.extend(by_id[current]["depends_on"])
                for node in normalized:
                    if node["id"] not in reachable_to_output:
                        errors.append(
                            f"Step {node['id']} is not connected to any output; "
                            "connect it downstream or remove it."
                        )
            if not errors and any(node["type"] == "input" for node in normalized):
                dependents: dict[str, list[str]] = {node["id"]: [] for node in normalized}
                for node in normalized:
                    for dep in node["depends_on"]:
                        if dep in dependents:
                            dependents[dep].append(node["id"])
                reachable_from_input: set[str] = set()
                stack = [node["id"] for node in normalized if node["type"] == "input"]
                while stack:
                    current = stack.pop()
                    if current in reachable_from_input:
                        continue
                    reachable_from_input.add(current)
                    stack.extend(dependents.get(current, []))
                for node in normalized:
                    if node["id"] not in reachable_from_input:
                        errors.append(
                            f"Step {node['id']} is not reachable from the workflow input; "
                            "connect it downstream of the input or remove it."
                        )
        return order, list(dict.fromkeys(errors))

    # Exposed for module-level schedule execution (workflow-bound schedules
    # run through the same validation as the workflow routes).
    application.state.workflow_validator = validate_workflow_graph

    @application.get("/api/workflows/graph")
    async def list_workflow_graphs(request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view saved workflows.")
        return {"workflows": services(request).platform.workflow_graphs(str(user["user_id"]), workspace_id)}

    @application.post("/api/workflows/graph")
    async def create_workflow_graph(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to save a workflow.")
        ordered, errors = validate_workflow_graph(
            payload.get("graph"), state.platform, workspace_id, str(user["user_id"]), state.graph
        )
        if errors:
            raise HTTPException(
                status_code=422, detail={"message": "Workflow needs changes before it can be saved.", "errors": errors}
            )
        # Keep optional scenario metadata attached to the saved graph (for
        # example is_demo / execution_mode / demo_scenario_id / source_type).
        graph_payload: dict[str, Any] = {"nodes": ordered}
        raw_meta = (payload.get("graph") or {}).get("metadata") if isinstance(payload.get("graph"), dict) else None
        if isinstance(raw_meta, dict) and raw_meta:
            graph_payload["metadata"] = {
                str(k): v for k, v in raw_meta.items() if isinstance(k, str) and isinstance(v, (str, bool, int, float))
            }
        try:
            workflow = state.platform.create_workflow_graph(
                str(user["user_id"]), workspace_id, str(payload.get("name", "")), graph_payload
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"workflow": workflow}

    @application.get("/api/workflow-templates")
    async def list_workflow_templates(request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view workflow templates.")
        templates = state.platform.list_workflow_templates(str(user["user_id"]), workspace_id)
        return {"templates": templates, "count": len(templates)}

    @application.post("/api/workflows/{workflow_id}/publish-template")
    async def publish_workflow_template(workflow_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to publish a workflow template.")
        tags = payload.get("tags") if isinstance(payload.get("tags"), list) else []
        try:
            workflow = state.platform.publish_workflow_template(
                workflow_id, str(user["user_id"]), workspace_id,
                visibility=str(payload.get("visibility") or "workspace"),
                category=str(payload.get("category") or "custom"),
                tags=[str(t) for t in tags],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"workflow": workflow}

    @application.post("/api/workflow-templates/{template_id}/install")
    async def install_workflow_template(template_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to install a workflow template.")
        try:
            workflow = state.platform.install_workflow_template(template_id, str(user["user_id"]), workspace_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"workflow": workflow, "source_template_id": template_id}

    @application.post("/api/workflows/{workflow_id}/validate")
    async def validate_saved_workflow(workflow_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to validate this workflow.")
        workflow = state.platform.workflow_graph(workflow_id, None, str(user["user_id"]), workspace_id)
        if not workflow:
            raise HTTPException(status_code=404, detail="Workflow not found")
        _, errors = validate_workflow_graph(workflow["graph"], state.platform, workspace_id, str(user["user_id"]), state.graph)
        return {"valid": not errors, "errors": errors, "workflow_id": workflow_id, "version_id": workflow["version_id"]}

    @application.get("/api/workflows/{workflow_id}/runs")
    async def list_workflow_runs(
        workflow_id: str, request: Request, limit: int = Query(default=50, ge=1, le=100)
    ) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to inspect workflow runs.")
        return {
            "runs": services(request).platform.workflow_runs(workflow_id, str(user["user_id"]), workspace_id, limit)
        }

    @application.get("/api/workflow-runs/{workflow_run_id}")
    async def get_workflow_run(workflow_run_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to inspect this run.")
        run = services(request).platform.workflow_run_detail(workflow_run_id, str(user["user_id"]), workspace_id)
        if not run:
            raise HTTPException(status_code=404, detail="Workflow run not found")
        return {"run": run}

    @application.post("/api/workflows/{workflow_id}/runs")
    async def run_workflow_graph(workflow_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to run a saved workflow.")
        workflow = state.platform.workflow_graph(
            workflow_id,
            str(payload.get("version_id")) if payload.get("version_id") else None,
            str(user["user_id"]),
            workspace_id,
        )
        if not workflow:
            raise HTTPException(status_code=404, detail="Workflow not found")
        ordered, errors = validate_workflow_graph(workflow["graph"], state.platform, workspace_id, str(user["user_id"]), state.graph)
        if errors:
            raise HTTPException(
                status_code=409, detail={"message": "This workflow is not ready to run.", "errors": errors}
            )
        if any(node.get("require_approval") for node in ordered):
            raise HTTPException(
                status_code=409,
                detail=(
                    "This workflow has approval-gated steps. Run it through the durable path "
                    "POST /api/workflows/{id}/runs/durable so each gated step pauses for human approval."
                ),
            )
        task = str(payload.get("input", "")).strip()
        if len(task) < 3:
            raise HTTPException(status_code=422, detail="Describe what you want the workflow to do.")
        platform = state.platform
        workflow_run_id = platform.start_workflow_run(
            workflow_id, workflow["version_id"], str(user["user_id"]), workspace_id, task
        )
        from app.workflow_langgraph import run_workflow_graph as run_dag

        run_started_ms = time.perf_counter()
        # LangGraph engine: same validated DAG, same execute_node executor â€”
        # adds concurrent independent branches, failure-stop conditional edges
        # and per-superstep streaming events to the ExecutionEventHub.
        workspace_token = set_current_workspace(workspace_id)
        try:
            steps, outputs, status = await run_dag(
                state,
                ordered=ordered,
                task=task,
                outputs={},
                workspace_id=workspace_id,
                user_id=str(user["user_id"]),
                events=getattr(state, "events", None),
                run_id=workflow_run_id,
            )
        finally:
            reset_current_workspace(workspace_token)
        result_payload = {
            "steps": steps,
            "outputs": outputs,
            "total_duration_ms": int((time.perf_counter() - run_started_ms) * 1000),
        }
        platform.finish_workflow_run(workflow_run_id, workspace_id, status, result_payload)
        platform.audit(str(user["user_id"]), workspace_id, "workflow.run", workflow_run_id)
        return {
            "run": {
                "workflow_run_id": workflow_run_id,
                "workflow_id": workflow_id,
                "version_id": workflow["version_id"],
                "status": status,
                **result_payload,
            }
        }

    @application.post("/api/workflows/{workflow_id}/runs/durable")
    async def run_workflow_graph_durable(workflow_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Start a checkpointed workflow run in the background.

        Same validation + execution engine as ``POST runs``; adds durable
        checkpoints at every step boundary, pause/resume, replay, recovery,
        per-node bounded retry, and per-node ``require_approval`` human
        checkpoints.  Returns immediately; poll
        ``GET /api/workflow-runs/{id}`` for step-level progress.
        """
        from app.workflow_durable import spawn_fresh

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to run a saved workflow.")
        user_id = str(user["user_id"])
        workflow = state.platform.workflow_graph(
            workflow_id, str(payload.get("version_id")) if payload.get("version_id") else None, user_id, workspace_id
        )
        if not workflow:
            raise HTTPException(status_code=404, detail="Workflow not found")
        ordered, errors = validate_workflow_graph(workflow["graph"], state.platform, workspace_id, str(user["user_id"]), state.graph)
        if errors:
            raise HTTPException(
                status_code=409, detail={"message": "This workflow is not ready to run.", "errors": errors}
            )
        task = str(payload.get("input", "")).strip()
        if len(task) < 3:
            raise HTTPException(status_code=422, detail="Describe what you want the workflow to do.")
        workflow_run_id = state.platform.start_workflow_run(
            workflow_id, workflow["version_id"], user_id, workspace_id, task
        )
        spawn_fresh(state, workflow_run_id, ordered, task, user_id=user_id, workspace_id=workspace_id)
        state.platform.audit(user_id, workspace_id, "workflow.durable_started", workflow_run_id)
        return {
            "run": {
                "workflow_run_id": workflow_run_id,
                "workflow_id": workflow_id,
                "version_id": workflow["version_id"],
                "status": "running",
            }
        }

    def _workflow_run_ctx(request: Request, workflow_run_id: str) -> tuple[Any, dict[str, Any], str, str, str]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage a workflow run.")
        user_id = str(user["user_id"])
        run = state.platform.workflow_run_detail(workflow_run_id, user_id, workspace_id)
        if not run:
            raise HTTPException(status_code=404, detail="Workflow run not found")
        return state, run, user_id, workspace_id, workflow_run_id

    @application.post("/api/workflow-runs/{workflow_run_id}/pause")
    async def pause_workflow_run(workflow_run_id: str, request: Request) -> dict[str, Any]:
        state, run, user_id, workspace_id, run_id = _workflow_run_ctx(request, workflow_run_id)
        if run["status"] == "running":
            state.platform.update_workflow_run(run_id, workspace_id, pause_requested=True)
            state.platform.audit(user_id, workspace_id, "workflow.pause", run_id)
        paused = run["status"] == "running"
        return {"run": {"workflow_run_id": run_id, "status": run["status"], "pause_requested": paused}}

    @application.post("/api/workflow-runs/{workflow_run_id}/resume")
    async def resume_workflow_run(workflow_run_id: str, request: Request) -> dict[str, Any]:
        from app.workflow_durable import restore_and_spawn

        state, run, user_id, workspace_id, run_id = _workflow_run_ctx(request, workflow_run_id)
        if run["status"] != "paused":
            raise HTTPException(status_code=409, detail=f"Run is {run['status']}, not paused.")
        state.platform.update_workflow_run(run_id, workspace_id, status="running", pause_requested=False)
        restore_and_spawn(state, run, user_id=user_id, workspace_id=workspace_id, workflow_run_id=run_id)
        state.platform.audit(user_id, workspace_id, "workflow.resume", run_id)
        return {"run": {"workflow_run_id": run_id, "status": "running"}}

    @application.post("/api/workflow-runs/{workflow_run_id}/recover")
    async def recover_workflow_run(workflow_run_id: str, request: Request) -> dict[str, Any]:
        """Restart a failed or paused run from its first incomplete step,
        reusing outputs from steps that already completed."""
        from app.workflow_durable import checkpoint_of, restore_and_spawn

        state, run, user_id, workspace_id, run_id = _workflow_run_ctx(request, workflow_run_id)
        if run["status"] not in {"failed", "partial", "paused", "rejected", "canceled"}:
            raise HTTPException(status_code=409, detail=f"Run is {run['status']}; nothing to recover.")
        checkpoint = checkpoint_of(run)
        pending = str(checkpoint.get("pending_node_id") or "")
        # Failed and blocked steps are incomplete: drop their records so the
        # loop re-executes failures and re-evaluates their blocked
        # descendants; completed/skipped records are reused as-is.
        steps = [
            step
            for step in (checkpoint.get("steps") or [])
            if step.get("step_id") != pending
            and str(step.get("status") or "") not in {"failed", "blocked"}
        ]
        checkpoint.update(
            steps=steps,
            pending_node_id="",
            awaiting_approval=False,
        )
        checkpoint.setdefault("approvals", checkpoint.get("approvals") or [])
        checkpoint.setdefault("approval_log", checkpoint.get("approval_log") or [])
        checkpoint.setdefault("ordered", checkpoint.get("ordered") or [])
        checkpoint.setdefault("outputs", checkpoint.get("outputs") or {})
        checkpoint.setdefault("next_index", int(checkpoint.get("next_index") or 0))
        # Restart at the first node without a reusable record: every failure
        # is retried, completed independent branches are not re-run.
        ordered_ids = [str(node.get("id")) for node in checkpoint["ordered"]]
        if ordered_ids:
            kept = {str(step.get("step_id")) for step in steps}
            checkpoint["next_index"] = next(
                (idx for idx, node_id in enumerate(ordered_ids) if node_id not in kept),
                len(ordered_ids),
            )
        checkpoint["task"] = checkpoint.get("task") or run.get("input_text") or ""
        state.platform.update_workflow_run(
            run_id, workspace_id, status="running", checkpoint=checkpoint, pause_requested=False
        )
        restore_and_spawn(
            state, {**run, "checkpoint": checkpoint}, user_id=user_id, workspace_id=workspace_id, workflow_run_id=run_id
        )
        state.platform.audit(user_id, workspace_id, "workflow.recover", run_id)
        return {
            "run": {
                "workflow_run_id": run_id,
                "status": "running",
                "recovered_from_step": pending or checkpoint.get("next_index"),
            }
        }

    @application.post("/api/workflow-runs/{workflow_run_id}/replay")
    async def replay_workflow_run(workflow_run_id: str, request: Request) -> dict[str, Any]:
        """Re-execute a recorded run as a NEW run on the same workflow
        version + input; the original run is preserved."""
        from app.workflow_durable import spawn_fresh

        state, run, user_id, workspace_id, run_id = _workflow_run_ctx(request, workflow_run_id)
        workflow = state.platform.workflow_graph(run["workflow_id"], run["version_id"], user_id, workspace_id)
        if not workflow:
            raise HTTPException(status_code=404, detail="Workflow version not found.")
        ordered, errors = validate_workflow_graph(workflow["graph"], state.platform, workspace_id, user_id, state.graph)
        if errors:
            raise HTTPException(
                status_code=409, detail={"message": "This workflow is not ready to run.", "errors": errors}
            )
        task = run.get("input_text") or ""
        if len(str(task).strip()) < 3:
            raise HTTPException(status_code=422, detail="Recorded run has no usable input.")
        new_run_id = state.platform.start_workflow_run(
            run["workflow_id"], run["version_id"], user_id, workspace_id, str(task)
        )
        spawn_fresh(state, new_run_id, ordered, str(task), user_id=user_id, workspace_id=workspace_id)
        state.platform.audit(user_id, workspace_id, "workflow.replay", run_id)
        return {
            "run": {
                "workflow_run_id": new_run_id,
                "replays": run_id,
                "workflow_id": run["workflow_id"],
                "status": "running",
            }
        }

    @application.post("/api/workflow-runs/{workflow_run_id}/approve")
    async def approve_workflow_checkpoint(
        workflow_run_id: str, request: Request, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return await _workflow_approval_decision(workflow_run_id, payload or {}, request, decision="approved")

    @application.post("/api/workflow-runs/{workflow_run_id}/reject")
    async def reject_workflow_checkpoint(
        workflow_run_id: str, request: Request, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        return await _workflow_approval_decision(workflow_run_id, payload or {}, request, decision="rejected")

    async def _workflow_approval_decision(
        workflow_run_id: str, payload: dict[str, Any], request: Request, *, decision: str
    ) -> dict[str, Any]:
        from app.workflow_durable import _result_payload, checkpoint_of, restore_and_spawn

        state, run, user_id, workspace_id, run_id = _workflow_run_ctx(request, workflow_run_id)
        if run["status"] != "awaiting_approval":
            raise HTTPException(status_code=409, detail=f"Run is {run['status']}, not awaiting approval.")
        checkpoint = checkpoint_of(run)
        pending = str(checkpoint.get("pending_node_id") or "")
        note = str(payload.get("note") or "")[:500]
        log = list(checkpoint.get("approval_log") or [])
        log.append(
            {
                "node_id": pending,
                "action": decision,
                "user_id": user_id,
                "at": datetime.now(UTC).isoformat(),
                "note": note,
            }
        )
        checkpoint["approval_log"] = log
        checkpoint["awaiting_approval"] = False
        checkpoint["pending_node_id"] = ""

        if decision == "approved":
            approvals = list(checkpoint.get("approvals") or [])
            if pending and pending not in approvals:
                approvals.append(pending)
            checkpoint["approvals"] = approvals
            state.platform.update_workflow_run(run_id, workspace_id, status="running", checkpoint=checkpoint)
            restore_and_spawn(
                state,
                {**run, "checkpoint": checkpoint},
                user_id=user_id,
                workspace_id=workspace_id,
                workflow_run_id=run_id,
            )
            state.platform.audit(user_id, workspace_id, "workflow.approve", f"{run_id}:{pending}")
            return {"run": {"workflow_run_id": run_id, "status": "running", "approved": pending}}

        result = _result_payload(checkpoint.get("steps") or [], checkpoint.get("outputs") or {})
        result["rejection"] = {"node_id": pending, "by": user_id, "note": note, "at": datetime.now(UTC).isoformat()}
        state.platform.update_workflow_run(
            run_id, workspace_id, status="rejected", checkpoint=checkpoint, result=result, finished=True
        )
        state.platform.audit(user_id, workspace_id, "workflow.reject", f"{run_id}:{pending}")
        return {"run": {"workflow_run_id": run_id, "status": "rejected", "rejected": pending, "note": note}}

    @application.get("/api/skills")
    async def list_skills(
        request: Request, q: str = Query(default="", max_length=300), category: str = Query(default="", max_length=60)
    ) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, _authenticated = session_context(request)
        del user
        skills = SkillsMarketplace(services(request).platform).list(workspace_id, query=q, category=category)
        return {"skills": skills, "count": len(skills)}

    @application.get("/api/skills/installed")
    async def list_installed_skills(request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to see installed skills.")
        return {"installed": SkillsMarketplace(services(request).platform).installed(workspace_id)}

    @application.get("/api/skills/{skill_id}")
    async def get_skill(skill_id: str, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, _authenticated = session_context(request)
        del user
        marketplace = SkillsMarketplace(services(request).platform)
        skill = marketplace.get(skill_id, workspace_id, include_private=True) if _authenticated else marketplace.get(
            skill_id, workspace_id
        )
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found")
        return {"skill": skill}

    @application.get("/api/skills/{skill_id}/versions")
    async def list_skill_versions(skill_id: str, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, _authenticated = session_context(request)
        del user
        return {"versions": SkillsMarketplace(services(request).platform).versions(skill_id, workspace_id)}

    @application.post("/api/skills")
    async def create_skill(payload: SkillCreate, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to publish a skill.")
        try:
            skill = SkillsMarketplace(services(request).platform).create(
                str(user["user_id"]),
                workspace_id,
                name=payload.name,
                instructions=payload.instructions,
                summary=payload.summary,
                category=payload.category,
                tags=payload.tags,
                capabilities=payload.capabilities,
                visibility=payload.visibility,
                version=payload.version,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409, detail="A skill with that name already exists in this workspace."
            ) from exc
        return {"skill": skill}

    @application.post("/api/skills/{skill_id}/versions")
    async def create_skill_version(skill_id: str, payload: SkillVersionCreate, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to version a skill.")
        try:
            version = SkillsMarketplace(services(request).platform).new_version(
                skill_id,
                str(user["user_id"]),
                workspace_id,
                version=payload.version,
                instructions=payload.instructions,
                summary=payload.summary,
                capabilities=payload.capabilities,
                changelog=payload.changelog,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise HTTPException(status_code=409, detail="That version already exists for this skill.") from exc
        return {"version": version}

    @application.post("/api/skills/{skill_id}/install")
    async def install_skill(skill_id: str, payload: SkillInstall, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to install a skill.")
        try:
            installation = SkillsMarketplace(services(request).platform).install(
                skill_id, str(user["user_id"]), workspace_id, version=payload.version
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"installation": installation}

    @application.post("/api/skills/{skill_id}/upgrade")
    async def upgrade_skill(skill_id: str, payload: SkillInstall, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage skills.")
        try:
            installation = SkillsMarketplace(services(request).platform).upgrade(
                skill_id, str(user["user_id"]), workspace_id, version=payload.version or ""
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"installation": installation}

    @application.post("/api/skills/{skill_id}/create-agent")
    async def create_agent_from_skill(skill_id: str, payload: SkillCreateAgent, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to create an agent.")
        try:
            agent = SkillsMarketplace(services(request).platform).create_agent_from_skill(
                skill_id, str(user["user_id"]), workspace_id, name=payload.name, visibility=payload.visibility
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"agent": agent}

    @application.get("/api/skills/{skill_id}/agents")
    async def skill_agents(skill_id: str, request: Request) -> dict[str, Any]:
        """Agents created from this skill (reuse provenance)."""
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view skill agents.")
        svc = SkillsMarketplace(services(request).platform)
        skill = svc.get(skill_id, workspace_id, include_private=False) or svc.get(
            skill_id, workspace_id, include_private=True
        )
        if not skill:
            raise HTTPException(status_code=404, detail="Skill not found.")
        if skill.get("visibility") != "public" and skill.get("workspace_id") != workspace_id:
            raise HTTPException(status_code=404, detail="Skill not found.")
        agents = svc.agents_for_skill(skill_id, workspace_id)
        return {"skill_id": skill_id, "agents": agents, "count": len(agents)}

    @application.patch("/api/skills/{skill_id}")
    async def update_skill(skill_id: str, payload: SkillUpdate, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to edit a skill.")
        try:
            skill = SkillsMarketplace(services(request).platform).update(
                skill_id,
                str(user["user_id"]),
                workspace_id,
                name=payload.name,
                summary=payload.summary,
                category=payload.category,
                tags=payload.tags,
                visibility=payload.visibility,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"skill": skill}

    @application.delete("/api/skills/{skill_id}")
    async def delete_skill(skill_id: str, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to remove a skill.")
        try:
            SkillsMarketplace(services(request).platform).delete(skill_id, str(user["user_id"]), workspace_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"deleted": True}

    @application.patch("/api/skills/installations/{installation_id}")
    async def toggle_skill_installation(installation_id: str, payload: SkillToggle, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage skills.")
        if not SkillsMarketplace(services(request).platform).set_enabled(
            installation_id, str(user["user_id"]), workspace_id, payload.enabled
        ):
            raise HTTPException(status_code=404, detail="Installed skill not found.")
        return {"enabled": payload.enabled}

    @application.delete("/api/skills/installations/{installation_id}")
    async def uninstall_skill(installation_id: str, request: Request) -> dict[str, Any]:
        from app.skills import SkillsMarketplace

        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage skills.")
        removed = SkillsMarketplace(services(request).platform).uninstall(
            installation_id, str(user["user_id"]), workspace_id
        )
        if not removed:
            raise HTTPException(status_code=404, detail="Installed skill not found.")
        return {"removed": True}

    @application.get("/api/notifications")
    async def list_notifications(request: Request, limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        rows = services(request).platform.notifications(str(user["user_id"]), workspace_id, limit)
        return {
            "notifications": rows,
            "unread": sum(1 for row in rows if row.get("read_at") is None),
        }

    @application.post("/api/notifications/read")
    async def read_notifications(payload: NotificationReadInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        updated = services(request).platform.mark_notifications_read(
            str(user["user_id"]), workspace_id, payload.ids or None
        )
        return {"updated": updated}

    @application.get("/api/audit")
    async def audit_log(request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        return {"entries": services(request).platform.audit_log(str(user["user_id"]), workspace_id, limit)}

    @application.get("/api/analytics")
    async def analytics(request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        rows = state.traces.result_rows(
            limit=2000, owner_user_id=str(user["user_id"]), owner_workspace_id=workspace_id
        )
        tool_providers = {tool.id: tool.provider_id for tool in state.graph.all()}
        return analytics_payload(rows, state.trust.all(), tool_providers)

    @application.get("/api/admin/flags")
    async def admin_flags(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        require_admin(user, workspace_id, state)
        return {"flags": state.platform.feature_flags()}

    @application.put("/api/admin/flags/{name}")
    async def update_flag(name: str, payload: FlagInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        require_admin(user, workspace_id, state)
        flag = state.platform.set_feature_flag(name, payload.enabled)
        if flag is None:
            raise HTTPException(status_code=404, detail="Feature flag not found")
        state.platform.audit(str(user["user_id"]), workspace_id, "flag.updated", f"{name}={payload.enabled}")
        return flag

    @application.get("/api/admin/overrides")
    async def admin_overrides(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        require_admin(user, workspace_id, state)
        rows = state.platform.overrides()
        overrides: list[dict[str, Any]] = [dict(row) for row in rows] if isinstance(rows, list) else []
        known = {str(item.get("tool_id")) for item in overrides}
        override_path = BASE_DIR / "data" / "overrides" / "pricing.yaml"
        if override_path.exists():
            import yaml

            try:
                data = yaml.safe_load(override_path.read_text(encoding="utf-8")) or {}
                file_overrides = data.get("tools", {}) if isinstance(data, dict) else {}
            except Exception:
                file_overrides = {}
            if isinstance(file_overrides, dict):
                for tool_id, item in file_overrides.items():
                    if tool_id in known or not isinstance(item, dict):
                        continue
                    overrides.append({"tool_id": str(tool_id), **item})
        return {"overrides": overrides}

    @application.put("/api/admin/overrides")
    async def update_override(payload: OverrideInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        require_admin(user, workspace_id, state)
        if state.graph.get(payload.tool_id) is None:
            raise HTTPException(status_code=404, detail="Tool not found")
        result = state.platform.set_override(payload.tool_id, payload.field_name, payload.value)
        state.platform.audit(
            str(user["user_id"]), workspace_id, "provider.override", f"{payload.tool_id}:{payload.field_name}"
        )
        return result

    @application.get("/api/webhooks")
    async def list_webhooks(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        return {"webhooks": services(request).platform.webhooks(str(user["user_id"]), workspace_id)}

    @application.post("/api/webhooks")
    async def create_webhook(payload: WebhookInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        try:
            services(request).platform.validate_webhook_url(payload.url)
            return services(request).platform.add_webhook(
                str(user["user_id"]), workspace_id, payload.url, payload.event
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.delete("/api/webhooks/{webhook_id}")
    async def delete_webhook(webhook_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        removed = services(request).platform.remove_webhook(str(user["user_id"]), workspace_id, webhook_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Webhook not found")
        return {"deleted": True, "webhook_id": webhook_id}

    @application.post("/api/webhooks/inbound/{schedule_id}")
    async def inbound_webhook_trigger(schedule_id: str, request: Request) -> dict[str, Any]:
        """Inbound event trigger: HMAC-signed webhook fires a workflow-bound schedule.

        The schedule's per-row ``trigger_secret`` signs the raw body
        (``X-AgentBazaar-Signature: sha256=<hex>`` or ``X-Hub-Signature-256``).
        No session/CSRF: the signature IS the credential (middleware exempts
        this path). Fires the bound workflow with the schedule task + payload.
        """
        state = services(request)
        schedule = state.platform.schedule_by_id(schedule_id)
        if not schedule or not schedule.get("enabled") or not schedule.get("workflow_id"):
            raise HTTPException(status_code=404, detail="No enabled workflow trigger for this schedule.")
        secret = str(schedule.get("trigger_secret") or "")
        if not secret:
            raise HTTPException(status_code=409, detail="This schedule has no trigger secret; recreate it.")
        raw = await request.body()
        signature = (
            request.headers.get("X-AgentBazaar-Signature")
            or request.headers.get("X-Hub-Signature-256")
            or ""
        ).strip()
        if signature.startswith("sha256="):
            signature = signature[len("sha256="):]
        expected = hmac.new(secret.encode(), raw, "sha256").hexdigest()
        if not signature or not hmac.compare_digest(signature, expected):
            raise HTTPException(status_code=401, detail="Invalid webhook signature.")
        try:
            payload_obj = json.loads(raw.decode("utf-8", "replace") or "{}")
        except (json.JSONDecodeError, UnicodeDecodeError):
            payload_obj = {}
        task_text = str(schedule["task"])
        if payload_obj:
            task_text = f"{task_text}\n\nWebhook payload: {json.dumps(payload_obj)[:2000]}"
        user_id = str(schedule.get("user_id") or "")
        workspace_id = str(schedule.get("workspace_id") or "")
        outcome = await _execute_workflow_run(
            state, str(schedule["workflow_id"]), user_id, workspace_id, task_text,
            validator=getattr(application.state, "workflow_validator", None),
        )
        state.platform.record_schedule_outcome(
            schedule_id, str(schedule.get("cadence") or "daily"),
            str(outcome.get("status") or ""), str(outcome.get("workflow_run_id") or ""),
            bump_next=False,
        )
        state.platform.audit(user_id, workspace_id, "webhook.triggered", f"{schedule_id}:{outcome.get('workflow_run_id')}")
        return {
            "schedule_id": schedule_id,
            "workflow_id": schedule["workflow_id"],
            "workflow_run_id": outcome.get("workflow_run_id"),
            "status": outcome.get("status"),
        }

    @application.get("/api/schedules")
    async def list_schedules(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        return {"schedules": services(request).platform.scheduled_runs(str(user["user_id"]), workspace_id)}

    @application.post("/api/schedules")
    async def create_schedule(payload: ScheduleInput, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        if payload.workflow_id and not state.platform.workflow_graph(
            payload.workflow_id, None, str(user["user_id"]), workspace_id
        ):
            raise HTTPException(status_code=404, detail="Workflow not found in this workspace")
        try:
            schedule = state.platform.add_scheduled_run(
                str(user["user_id"]), workspace_id, payload.task, payload.cadence, payload.workflow_id
            )
            return {"schedule": schedule}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @application.delete("/api/schedules/{schedule_id}")
    async def delete_schedule(schedule_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        removed = services(request).platform.remove_scheduled_run(str(user["user_id"]), workspace_id, schedule_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Schedule not found")
        return {"deleted": True, "schedule_id": schedule_id}

    @application.post("/api/schedules/run-due")
    async def run_due_schedules(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        require_admin(user, workspace_id, services(request))
        return {"ran": await _run_due_schedules(request.app)}

    @application.patch("/api/schedules/{schedule_id}")
    async def update_schedule(schedule_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        workflow_id = str(payload["workflow_id"]) if isinstance(payload.get("workflow_id"), str) else None
        if workflow_id:
            if not state.platform.workflow_graph(workflow_id, None, str(user["user_id"]), workspace_id):
                raise HTTPException(status_code=404, detail="Workflow not found in this workspace")
        try:
            updated = state.platform.update_scheduled_run(
                str(user["user_id"]),
                workspace_id,
                schedule_id,
                task=str(payload["task"]) if isinstance(payload.get("task"), str) else None,
                cadence=str(payload["cadence"]) if isinstance(payload.get("cadence"), str) else None,
                enabled=bool(payload["enabled"]) if isinstance(payload.get("enabled"), bool) else None,
                workflow_id=workflow_id,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        return {"schedule": updated}

    @application.post("/api/schedules/{schedule_id}/run-now")
    async def run_schedule_now(schedule_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        require_admin(user, workspace_id, services(request))
        state = services(request)
        schedule = next(
            (row for row in state.platform.scheduled_runs(str(user["user_id"]), workspace_id) if row["schedule_id"] == schedule_id),
            None,
        )
        if schedule is None:
            raise HTTPException(status_code=404, detail="Schedule not found")
        schedule = {**schedule, "user_id": str(user["user_id"]), "workspace_id": workspace_id}
        try:
            outcome = await _execute_schedule(state, schedule, validator=validate_workflow_graph)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        return {"schedule_id": schedule_id, "task_id": outcome["task_id"], "workflow_id": schedule.get("workflow_id") or None, "status": outcome["status"]}

    @application.get("/api/cache")
    async def cache_status(request: Request) -> dict[str, Any]:
        state = services(request)
        return {"entries": state.cache.count(), "ttl_seconds": state.settings.cache_ttl_seconds}

    @application.delete("/api/cache")
    async def clear_cache(request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        require_admin(user, workspace_id, state)
        cleared = state.cache.clear()
        state.platform.audit(str(user["user_id"]), workspace_id, "cache.cleared", f"{cleared} entries")
        return {"cleared": cleared}

    @application.get("/api/api-keys")
    async def list_api_keys(request: Request) -> dict[str, Any]:
        user, _, _ = session_context(request)
        return {"keys": services(request).platform.api_keys(str(user["user_id"]))}

    @application.post("/api/api-keys")
    async def save_api_key(payload: ApiKeyInput, request: Request) -> dict[str, Any]:
        user, _, _ = session_context(request)
        state = services(request)
        try:
            state.platform.set_api_key(str(user["user_id"]), payload.provider, payload.key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"keys": state.platform.api_keys(str(user["user_id"]))}

    @application.delete("/api/api-keys/{provider}")
    async def delete_api_key(provider: str, request: Request) -> dict[str, Any]:
        user, _, _ = session_context(request)
        removed = services(request).platform.delete_api_key(str(user["user_id"]), provider)
        if not removed:
            raise HTTPException(status_code=404, detail="Credential not found")
        return {"deleted": True, "provider": provider}

    @application.get("/api/workspace/export")
    async def export_workspace(request: Request) -> Response:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        payload = state.platform.workspace_export(str(user["user_id"]), workspace_id)
        state.platform.audit(str(user["user_id"]), workspace_id, "workspace.exported")
        body = json.dumps(payload, indent=2, default=str).encode("utf-8")
        return Response(
            content=body,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="agent-bazaar-{workspace_id}.json"'},
        )

    @application.post("/api/workspace/import")
    async def import_workspace(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        result = state.platform.workspace_import(str(user["user_id"]), workspace_id, payload)
        state.platform.audit(str(user["user_id"]), workspace_id, "workspace.imported")
        return result

    @application.get("/api/health", response_model=HealthResponse)
    async def health(request: Request) -> HealthResponse:
        state = services(request)
        return HealthResponse(
            app=state.settings.app_name,
            version=__version__,
            mode="offline" if state.settings.offline_mode else "live",
            tools=len(state.graph.all()),
            llm_enabled=state.llm.enabled,
            llm_provider=(state.llm.provider or state.settings.llm_provider or "none").strip().lower(),
            llm_model=state.settings.llm_model or "",
            llm_status=str(state.llm.status_snapshot().get("status") or "unknown"),
        )

    @application.get("/api/llm/status")
    async def llm_status(request: Request, probe: bool = True) -> dict[str, Any]:
        """Safe provider status. Never returns the key; probes auth only on request."""
        state = services(request)
        return await state.llm.probe() if probe else state.llm.status_snapshot()

    @application.get("/readyz")
    async def readyz(request: Request) -> JSONResponse:
        state = getattr(request.app.state, "services", None)
        providers = len(state.providers.all()) if state is not None else 0
        ready = state is not None and providers > 0
        return JSONResponse(
            status_code=200 if ready else 503,
            content={
                "ready": ready,
                "providers": providers,
                "mode": "offline" if state and state.settings.offline_mode else "live",
            },
        )

    @application.get("/health")
    async def health_alias(request: Request) -> JSONResponse:
        # Alias of /readyz: external supervisors probe /health and treat 404 as down.
        return await readyz(request)

    @application.get("/api/health/ready")
    async def health_ready(request: Request) -> dict[str, Any]:
        state = services(request)
        graph_ready = len(state.graph.all()) > 0
        ontology_ready = len(state.ontology.concepts) > 0
        ready_flag = graph_ready and ontology_ready
        return {
            "status": "ready" if ready_flag else "not_ready",
            "ready": ready_flag,
            "checks": {
                "graph": graph_ready,
                "ontology": ontology_ready,
                "knowledge_layer": state.knowledge is not None,
            },
            "tools": len(state.graph.all()),
            "concepts": len(state.ontology.concepts),
        }

    @application.get("/metrics")
    @application.get("/api/metrics")
    async def metrics(request: Request) -> Response:
        state = services(request)
        snapshot = request.app.state.metrics.snapshot()
        lines = [
            "# HELP agent_bazaar_requests_total Total HTTP requests served.",
            "# TYPE agent_bazaar_requests_total counter",
            f"agent_bazaar_requests_total {snapshot['requests']}",
            "# HELP agent_bazaar_request_errors_total Total HTTP 5xx responses.",
            "# TYPE agent_bazaar_request_errors_total counter",
            f"agent_bazaar_request_errors_total {snapshot['errors']}",
            "# HELP agent_bazaar_http_requests_total Number of HTTP requests served.",
            "# TYPE agent_bazaar_http_requests_total counter",
            f"agent_bazaar_http_requests_total {snapshot['requests']}",
            "# HELP agent_bazaar_http_errors_total Number of HTTP 5xx responses.",
            "# TYPE agent_bazaar_http_errors_total counter",
            f"agent_bazaar_http_errors_total {snapshot['errors']}",
            "# HELP agent_bazaar_tools_total Tools loaded in the catalogue.",
            "# TYPE agent_bazaar_tools_total gauge",
            f"agent_bazaar_tools_total {len(state.providers.all())}",
        ]
        for key, value in snapshot["statuses"].items():
            lines.append(f'agent_bazaar_responses_total{{status="{key}"}} {value}')
        for provider in state.providers.all():
            score = state.trust.get(provider.provider_id).get("score", 0.0)
            lines.append(f'agent_bazaar_trust_score{{provider="{provider.provider_id}"}} {float(score):.4f}')
        return Response("\n".join(lines) + "\n", media_type="text/plain; version=0.0.4")

    @application.get("/api/ontology")
    async def ontology(request: Request) -> dict[str, Any]:
        state = services(request)
        return {
            "summary": state.ontology.summary(),
            "concepts": [state.ontology.concept_payload(name) for name in sorted(state.ontology.concepts)],
            "units": [state.ontology.unit_payload(name) for name in sorted(state.ontology.units)],
            "capabilities": state.ontology.capabilities,
        }

    @application.get("/api/knowledge")
    async def knowledge(request: Request) -> dict[str, Any]:
        state = services(request)
        layer = state.knowledge
        if layer is None:
            return {
                "available": False,
                "backend": state.settings.knowledge_backend,
                "reason": "knowledge layer artifacts are not available",
            }
        store = layer.store
        stats = store.describe_graph()
        return {
            "available": True,
            "backend": state.settings.knowledge_backend,
            "graph": stats,
            "concepts": len(store.list_concepts()),
            "tools": [summary.model_dump(mode="json") for summary in store.list_tools()],
            "graph_file": str(state.settings.knowledge_graph_file),
            "ontology_file": str(state.settings.knowledge_ontology_file),
        }

    @application.get("/api/admin/stats")
    async def admin_stats(request: Request) -> dict[str, Any]:
        state = services(request)
        started_at = float(getattr(request.app.state, "started_at", time.time()))
        return {
            "version": __version__,
            "uptime_seconds": round(time.time() - started_at, 3),
            "mode": "offline" if state.settings.offline_mode else "live",
            "requests": request.app.state.metrics.snapshot(),
            "jobs": state.jobs.list(limit=20),
            "webhooks": state.webhooks.list(),
            "knowledge_available": state.knowledge is not None,
            "rate_limit": {
                "enabled": state.settings.rate_limit_enabled,
                "requests": state.settings.rate_limit_requests,
                "window_seconds": state.settings.rate_limit_window_seconds,
            },
        }

    @application.get("/api/admin/versions")
    async def admin_versions(request: Request) -> dict[str, Any]:
        state = services(request)
        return build_version_manifest(
            state.settings,
            ontology_concepts=len(state.ontology.concepts),
            graph_tools=len(state.graph.all()),
        )

    @application.post("/api/admin/cache/clear")
    async def admin_clear_cache(request: Request) -> dict[str, Any]:
        services(request).cache.clear()
        return {"status": "cleared"}

    @application.get("/api/admin/webhooks")
    async def admin_list_webhooks(request: Request) -> dict[str, Any]:
        return {"webhooks": services(request).webhooks.list()}

    @application.post("/api/admin/webhooks")
    async def admin_create_webhook(payload: WebhookInput, request: Request) -> dict[str, Any]:
        events = payload.events or [payload.event]
        try:
            webhook = services(request).webhooks.register(
                payload.url,
                events=events,
                secret=payload.secret,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"webhook": webhook}

    @application.delete("/api/admin/webhooks/{webhook_id}")
    async def admin_delete_webhook(webhook_id: str, request: Request) -> dict[str, Any]:
        if not services(request).webhooks.delete(webhook_id):
            raise HTTPException(status_code=404, detail="Webhook not found")
        return {"deleted": True, "webhook_id": webhook_id}

    @application.get("/api/admin/jobs")
    async def admin_list_jobs(request: Request, limit: int = Query(default=20, ge=1, le=100)) -> dict[str, Any]:
        return {"jobs": services(request).jobs.list(limit=limit)}

    @application.get("/api/admin/jobs/{job_id}")
    async def admin_get_job(job_id: str, request: Request) -> dict[str, Any]:
        job = services(request).jobs.get(job_id)
        if job is None:
            raise HTTPException(status_code=404, detail="Job not found")
        return {"job": job}

    @application.post("/api/admin/jobs")
    async def admin_submit_job(payload: JobInput, request: Request) -> dict[str, Any]:
        state = services(request)
        functions = {
            "export_graph": state.export_graph,
            "export_graph_jsonld": state.export_graph_jsonld,
            "reset_demo": state.reset_demo,
        }
        job = state.jobs.submit(payload.kind, functions[payload.kind])
        return {"job": job}

    @application.get("/api/admin/graph.jsonld")
    async def admin_export_graph_jsonld(request: Request) -> dict[str, Any]:
        state = services(request)
        exported = state.export_graph_jsonld()
        if not exported:
            raise HTTPException(status_code=503, detail="JSON-LD export unavailable")
        return {"exported": True, "path": str(state.settings.runtime_dir / "knowledge_graph.jsonld")}

    @application.get("/api/providers")
    async def providers(request: Request) -> dict[str, Any]:
        state = services(request)
        return {"providers": state.providers.status()}

    @application.get("/api/providers/health")
    async def provider_health(request: Request) -> dict[str, Any]:
        state = services(request)
        trust_rows = {item["provider_id"]: item for item in state.trust.all()}
        health = []
        for provider in state.providers.status():
            trust = trust_rows.get(provider["provider_id"], {})
            score = float(trust.get("score", 0.5))
            health.append(
                {
                    **provider,
                    "trust_score": score,
                    "health_score": round(score * 100, 2),
                    "demoted": bool(trust.get("demoted", False)),
                    "calls": int(trust.get("calls", 0)),
                    "probes": int(trust.get("probes", 0)),
                }
            )
        return {"providers": health}

    @application.get("/api/admin/analytics")
    async def admin_analytics(request: Request, limit: int = Query(default=10, ge=1, le=100)) -> dict[str, Any]:
        state = services(request)
        recent = state.traces.list_results(limit=limit)
        return {
            "provider_count": len(state.providers.all()),
            "tool_count": len(state.graph.all()),
            "concept_count": len(state.ontology.concepts) if hasattr(state.ontology, "concepts") else 0,
            "webhook_count": len(state.webhooks.list()),
            "job_count": len(state.jobs.list(limit=100)),
            "recent_tasks": recent,
            "trust": state.trust.all(),
            "mode": "offline" if state.settings.offline_mode else "live",
        }

    @application.get("/api/mcp/servers")
    async def mcp_servers(request: Request) -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return {"servers": state.mcp_manager.servers()}

    @application.post("/api/mcp/discover/{server_id}")
    async def mcp_discover(server_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return {"server_id": server_id, "tools": state.mcp_manager.discover(server_id)}

    @application.get("/api/mcp/tools")
    async def mcp_tools(request: Request, server_id: str | None = None) -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return {"tools": state.mcp_manager.tools(server_id)}

    @application.post("/api/mcp/call")
    async def mcp_call(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return await state.mcp_manager.call(
            str(payload.get("server_id", "local")),
            str(payload.get("tool", "")),
            payload.get("arguments") or {},
        )

    @application.get("/api/mcp/resources")
    async def mcp_resources(request: Request, server_id: str = "local") -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return {"server_id": server_id, "resources": state.mcp_manager.resources(server_id)}

    @application.get("/api/mcp/resources/{name}")
    async def mcp_read_resource(name: str, request: Request) -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return state.mcp_manager.read_resource(name, state)

    @application.get("/api/mcp/prompts")
    async def mcp_prompts(request: Request, server_id: str = "local") -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return {"server_id": server_id, "prompts": state.mcp_manager.prompts(server_id)}

    @application.get("/api/mcp/audit")
    async def mcp_audit(request: Request, limit: int = 100) -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        return {"events": state.mcp_manager.audit_log(limit)}

    @application.get("/api/mcp/registry/search")
    async def mcp_registry_search(request: Request, q: str = "", limit: int = 12) -> dict[str, Any]:
        """Discover MCP servers in the official MCP Registry (discovery only)."""
        from app.mcp.registry_discovery import McpRegistryError, search_mcp_registry

        services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to search the MCP Registry.")
        try:
            results = await run_in_threadpool(search_mcp_registry, q, max(1, min(50, limit)))
        except McpRegistryError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"query": q, "results": results}

    @application.post("/mcp")
    async def mcp_jsonrpc(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        assert state.mcp_manager is not None
        method = payload.get("method")
        params = payload.get("params") or {}
        rpc_id = payload.get("id")
        try:
            if method == "tools/list":
                result = {"tools": state.mcp_manager.tools(params.get("server_id"))}
            elif method == "tools/call":
                result = await state.mcp_manager.call(
                    str(params.get("server_id", "local")),
                    str(params.get("name", "")),
                    params.get("arguments") or {},
                )
            elif method == "resources/list":
                result = {"resources": state.mcp_manager.resources(str(params.get("server_id", "local")))}
            elif method == "resources/read":
                result = state.mcp_manager.read_resource(str(params.get("name", "")), state)
            elif method == "prompts/list":
                result = {"prompts": state.mcp_manager.prompts(str(params.get("server_id", "local")))}
            elif method == "prompts/get":
                result = {"name": params.get("name"), "description": "Agent Bazaar prompt template"}
            else:
                raise ValueError(f"Unknown MCP method: {method}")
            return {"jsonrpc": "2.0", "id": rpc_id, "result": result}
        except Exception as exc:
            return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": -32000, "message": str(exc)}}

    @application.post("/api/auth/signup")
    async def auth_signup(payload: dict[str, Any], request: Request, response: Response) -> dict[str, Any]:
        state = services(request)
        email = str(payload.get("email", "")).strip()
        password = str(payload.get("password", ""))
        display_name = str(payload.get("display_name", "") or email.split("@")[0])
        try:
            state.platform.create_user(email, password, display_name)
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
        login_token = state.platform.login(email, password)
        if login_token is None:
            raise HTTPException(status_code=400, detail="Account created, but sign-in failed")
        token, user = login_token
        attach_session(response, state, token, request)
        workspace_id = state.platform.preferred_workspace(str(user["user_id"]))
        state.platform.audit(str(user["user_id"]), workspace_id, "account.signup")
        return {"user": {**user, "id": user["user_id"]}}

    @application.get("/api/auth/settings")
    async def auth_settings_get(request: Request) -> dict[str, Any]:
        user, _, _ = session_context(request)
        return {"settings": services(request).platform.settings(str(user["user_id"]))}

    @application.put("/api/auth/settings")
    async def auth_settings_put(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        settings = state.platform.update_settings(str(user["user_id"]), payload)
        state.platform.audit(str(user["user_id"]), workspace_id, "settings.updated")
        return {"settings": settings}

    @application.post("/api/tasks/{task_id}/save")
    async def save_task_alias(task_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        result = state.traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Task not found")
        title = str(payload.get("title") or payload.get("note") or result.task[:120])
        return {"saved_task": state.platform.save_task(str(user["user_id"]), workspace_id, task_id, title)}

    @application.get("/api/tasks/saved")
    async def saved_tasks(request: Request, q: str = "") -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        rows = services(request).platform.saved_tasks(str(user["user_id"]), workspace_id)
        if q:
            needle = q.lower()
            rows = [row for row in rows if needle in json.dumps(row).lower()]
        return {"saved_tasks": rows}

    @application.post("/api/auth/api-keys")
    async def api_keys_create(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        state = services(request)
        provider = str(payload.get("name") or payload.get("provider") or "").strip()
        value = str(payload.get("value") or payload.get("key") or "").strip()
        try:
            state.platform.set_api_key(str(user["user_id"]), provider, value)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.platform.audit(str(user["user_id"]), workspace_id, "api_key.saved", provider)
        return {"api_key": {"provider": provider}}

    @application.get("/api/auth/api-keys")
    async def api_keys_list(request: Request) -> dict[str, Any]:
        user, _, _ = session_context(request)
        return {"api_keys": services(request).platform.api_keys(str(user["user_id"]))}

    @application.get("/api/audit-log")
    async def audit_log_alias(request: Request, limit: int = 100) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        return {"events": services(request).platform.audit_log(str(user["user_id"]), workspace_id, limit)}

    @application.post("/api/admin/overrides/{tool_id}/review")
    async def admin_review_override(tool_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        path = BASE_DIR / "data" / "overrides" / "pricing.yaml"
        if not path.exists():
            raise HTTPException(status_code=404, detail="override file not found")
        import yaml

        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        tools = data.setdefault("tools", {})
        if tool_id not in tools or not isinstance(tools[tool_id], dict):
            raise HTTPException(status_code=404, detail="override not found")
        tools[tool_id]["reviewer"] = str(payload.get("reviewer", "")).strip()
        tools[tool_id]["checked_at"] = str(payload.get("checked_at", datetime.now(UTC).date().isoformat()))
        tools[tool_id]["note"] = str(payload.get("note", tools[tool_id].get("note", "")))
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        user, workspace_id, _ = session_context(request)
        state.platform.audit(
            str(user["user_id"]), workspace_id, "review_override", f"{tool_id}:{tools[tool_id]['reviewer']}"
        )
        return {"tool_id": tool_id, "override": tools[tool_id]}

    @application.get("/api/providers/select")
    async def provider_select(capability: str, request: Request) -> dict[str, Any]:
        return services(request).providers.select_provider(capability)

    @application.get("/api/agents")
    async def agents(request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        definitions = (
            state.platform.list_agents(
                str(user["user_id"]), workspace_id,
                include_archived=request.query_params.get("archived") == "1",
            )
            if authenticated else []
        )
        for item in definitions:
            if item.get("owner_user_id") != str(user["user_id"]):
                item.pop("owner_user_id", None)
                item.pop("workspace_id", None)
        return {"agents": definitions, "runtime_agents": state.agents.agents()}

    @application.post("/api/agents")
    async def create_agent(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to create an agent.")
        capability_ids = payload.get("capabilities", []) if isinstance(payload.get("capabilities", []), list) else []
        unknown = [str(item) for item in capability_ids if state.graph.get(str(item)) is None]
        if unknown:
            raise HTTPException(status_code=422, detail=f"Unknown service IDs: {', '.join(unknown[:5])}")
        try:
            agent = state.platform.create_agent(
                str(user["user_id"]), workspace_id, str(payload.get("name", "")),
                str(payload.get("summary", "")), str(payload.get("instructions", "")),
                capability_ids,
                str(payload.get("category", "custom")), str(payload.get("visibility", "private")),
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"agent": agent}

    @application.post("/api/github-import/inspect")
    async def github_inspect(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Statically inspect a GitHub repository. Never executes repo code."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to inspect a repository.")
        url = str(payload.get("url") or "").strip()
        try:
            from app.github_import import inspect_repository, inspection_to_dict, parse_repo_url

            parse_repo_url(url)  # fail fast on bad URLs before any network call
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        available = set()
        try:
            available = {str(t.id) for t in state.graph.all()}
        except Exception:  # noqa: BLE001 - capability mapping is best-effort
            available = set()
        inspection = await inspect_repository(url, available_tools=available)
        if inspection.error and not inspection.ok:
            raise HTTPException(status_code=422, detail=inspection.error)
        state.platform.audit(
            str(user["user_id"]), workspace_id, "github_import.inspected",
            f"{inspection.owner}/{inspection.repo}",
        )
        return {"inspection": inspection_to_dict(inspection)}

    @application.post("/api/github-import/approve")
    async def github_approve(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Register an inspected repository as a real AgentBazaar agent.

        The agent runs on AgentBazaar's own runtime with the platform's
        registered tools â€” repository code is never executed.
        """
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to import an agent.")
        url = str(payload.get("url") or "").strip()
        if not bool(payload.get("acknowledged")):
            raise HTTPException(
                status_code=422,
                detail="Confirm you reviewed the inspection before importing.",
            )
        from app.github_import import inspect_repository, parse_repo_url

        try:
            owner, repo = parse_repo_url(url)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        available = set()
        try:
            available = {str(t.id) for t in state.graph.all()}
        except Exception:  # noqa: BLE001
            available = set()
        inspection = await inspect_repository(url, available_tools=available)
        if not inspection.ok:
            raise HTTPException(status_code=422, detail=inspection.error or "Inspection failed.")
        if inspection.compatibility == "unsupported":
            raise HTTPException(status_code=422, detail=inspection.compatibility_reason)

        contract = inspection.proposed or {}
        name = str(payload.get("name") or contract.get("name") or repo)[:120]
        summary = str(payload.get("summary") or contract.get("summary") or "")[:500]
        instructions = str(payload.get("instructions") or contract.get("instructions") or "")
        capabilities = payload.get("capabilities")
        if not isinstance(capabilities, list):
            capabilities = contract.get("capabilities") or []
        # Only accept capabilities that exist in this workspace's tool graph.
        resolved = [str(c) for c in capabilities if str(c) in available][:12]
        unknown = [str(c) for c in capabilities if str(c) not in available]
        try:
            agent = state.platform.create_agent(
                str(user["user_id"]), workspace_id, name, summary, instructions,
                resolved, "imported", "private",
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        state.platform.audit(
            str(user["user_id"]), workspace_id, "github_import.approved",
            f"{owner}/{repo}:{agent.get('agent_id', '')}",
        )
        return {
            "agent": agent,
            "import": {
                "source": f"github:{owner}/{repo}",
                "compatibility": inspection.compatibility,
                "frameworks": inspection.frameworks,
                "files_scanned": inspection.files_scanned,
                "risks": inspection.risks,
                "unmapped_capabilities": unknown,
                "code_executed": False,
            },
        }

    @application.get("/api/marketplace/agents")
    async def marketplace_agents(
        request: Request,
        q: str = Query(default="", max_length=500),
        category: str = Query(default="", max_length=120),
        capability: str = Query(default="", max_length=200),
        provider: str = Query(default="", max_length=200),
        installed_only: bool = False,
        min_trust: float = Query(default=0.0, ge=0.0, le=1.0),
        evidence_level: str = Query(default="", max_length=40),
        sort: str = Query(default="updated", max_length=40),
        page: int = Query(default=1, ge=1),
        page_size: int = Query(default=12, ge=1, le=100),
    ) -> dict[str, Any]:
        from app.marketplace import list_marketplace

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        return list_marketplace(
            state,
            user_id=str(user["user_id"]),
            workspace_id=workspace_id,
            authenticated=authenticated,
            q=q,
            category=category,
            capability=capability,
            provider=provider,
            installed_only=installed_only,
            min_trust=min_trust,
            evidence_level=evidence_level,
            sort=sort,
            page=page,
            page_size=page_size,
        )

    @application.get("/api/marketplace/compare")
    async def marketplace_compare(
        request: Request,
        ids: str = Query(default="", max_length=1000),
    ) -> dict[str, Any]:
        from app.marketplace import _installations_by_agent, agent_detail, compare_agents

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        requested = [item.strip() for item in ids.split(",") if item.strip()][:4]
        if len(requested) < 2:
            raise HTTPException(status_code=422, detail="Select at least two agents to compare.")
        installations = _installations_by_agent(state, str(user["user_id"]), workspace_id, authenticated)
        detailed: list[dict[str, Any]] = []
        not_found: list[str] = []
        for agent_id in requested:
            agent = (
                state.platform.agent(agent_id, str(user["user_id"]), workspace_id)
                if authenticated
                else state.platform.agent(agent_id, public_only=True)
            )
            if not agent or agent.get("version_status") != "published":
                not_found.append(agent_id)
                continue
            detailed.append(agent_detail(state, agent, installations))
        result = compare_agents(detailed)
        result["not_found"] = not_found
        return result

    @application.post("/api/marketplace/discover")
    async def marketplace_discover(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        from app.marketplace import discover

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        task = str(payload.get("q") or payload.get("task") or payload.get("query") or "").strip()
        if len(task) < 3:
            raise HTTPException(status_code=422, detail="Describe what you want to accomplish.")
        limit = payload.get("limit", 10)
        try:
            limit = max(1, min(50, int(limit)))
        except (TypeError, ValueError):
            limit = 10
        result = discover(
            state,
            user_id=str(user["user_id"]),
            workspace_id=workspace_id,
            authenticated=authenticated,
            query=task[:500],
            limit=limit,
        )
        state.platform.audit(str(user["user_id"]), workspace_id, "marketplace.discover", task[:200])
        return result

    @application.get("/api/marketplace/agents/{agent_id}/install-check")
    async def marketplace_install_check(agent_id: str, request: Request) -> dict[str, Any]:
        from app.marketplace import _installations_by_agent, agent_detail

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to check installation eligibility.")
        agent = state.platform.agent(agent_id, str(user["user_id"]), workspace_id)
        if not agent or agent.get("version_status") != "published":
            raise HTTPException(status_code=404, detail="Published agent not found")
        installations = _installations_by_agent(state, str(user["user_id"]), workspace_id, authenticated)
        detailed = agent_detail(state, agent, installations)
        missing = detailed["missing_dependencies"]
        return {
            "agent_id": agent_id,
            "version_id": agent.get("version_id"),
            "published": True,
            "eligible": not missing,
            "already_installed": bool(detailed["install_status"]["installed"]),
            "installation": detailed["install_status"],
            "dependencies": detailed["dependencies"],
            "missing_dependencies": missing,
            "requirements": (
                ["All declared tools are present in the catalogue."]
                if not missing
                else [f"Unavailable capability in catalogue: {item}" for item in missing]
            ),
            "configuration_required": [],
            "message": (
                "This agent is already installed in your workspace."
                if detailed["install_status"]["installed"]
                else "This agent can be installed."
                if not missing
                else "Install anyway? Some declared capabilities are unavailable in the current catalogue."
            ),
        }

    @application.get("/api/marketplace/agents/{agent_id}")
    async def marketplace_agent_detail(agent_id: str, request: Request) -> dict[str, Any]:
        from app.marketplace import _installations_by_agent, agent_detail

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        agent = (
            state.platform.agent(agent_id, str(user["user_id"]), workspace_id)
            if authenticated
            else state.platform.agent(agent_id, public_only=True)
        )
        if not agent or agent.get("version_status") != "published":
            raise HTTPException(status_code=404, detail="Published agent not found")
        installations = _installations_by_agent(state, str(user["user_id"]), workspace_id, authenticated)
        return {"agent": agent_detail(state, agent, installations)}

    @application.get("/api/marketplace/match")
    async def marketplace_match(
        request: Request,
        capability: str = Query(default="", max_length=120),
        q: str = Query(default="", max_length=500),
        min_trust: float = Query(default=0.0, ge=0.0, le=1.0),
        require_evidence: bool = False,
        limit: int = Query(default=10, ge=1, le=100),
    ) -> dict[str, Any]:
        """Ranked capability/provider matching via the wired CapabilityMarketplace.

        Ranking logic lives in CapabilityMarketplace.match (trust + evidence);
        this endpoint only resolves capability (from ?q= via the retriever when
        omitted) and serializes results with reasons and evidence references.
        """
        state = services(request)
        market = getattr(state, "marketplace", None)
        if market is None:
            return {"capability": capability, "matches": [], "count": 0}
        resolved = capability.strip()
        if not resolved and q.strip():
            hits = state.retriever.search(q.strip(), top_k=1)
            if hits:
                resolved = str(hits[0][0].capability or "")
        if not resolved:
            return {"capability": resolved, "matches": [], "count": 0}
        matches = market.match(resolved, min_trust=min_trust, require_evidence=require_evidence)[:limit]
        return {
            "capability": resolved,
            "count": len(matches),
            "matches": [
                {
                    "provider": m.listing.provider,
                    "capability": m.listing.capability,
                    "kind": m.listing.kind,
                    "description": m.listing.description,
                    "trust": m.listing.trust,
                    "evidence": m.listing.evidence,
                    "score": m.score,
                    "reasons": m.reasons,
                }
                for m in matches
            ],
        }

    @application.get("/api/agent-search")
    async def agent_search(
        request: Request,
        q: str = Query(default="", max_length=500),
        limit: int = Query(default=10, ge=1, le=50),
    ) -> dict[str, Any]:
        """Ranked natural-language discovery over published agents.

        Scoring is deterministic over real stored fields and measured trust;
        no match scores are invented.  External registered agents are listed
        separately at ``GET /api/external-agents``.
        """
        from app.agents.agent_discovery import rank_agents

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        agents = (
            state.platform.list_agents(str(user["user_id"]), workspace_id)
            if authenticated
            else state.platform.list_agents(public_only=True)
        )
        published = [item for item in agents if item.get("version_status") == "published"]
        for item in published:
            item.pop("owner_user_id", None)
            item.pop("workspace_id", None)

        tools = {tool.id: tool for tool in state.graph.all()}

        def tool_for(tool_id: str) -> dict[str, Any] | None:
            tool = tools.get(tool_id)
            if tool is None:
                return None
            try:
                return tool.model_dump(mode="json")
            except AttributeError:
                return dict(tool)  # pragma: no cover - non-pydantic graphs

        def trust_for(provider_id: str, capability: str = "") -> dict[str, Any]:
            try:
                return state.trust.get(provider_id, capability or None)
            except TypeError:
                return state.trust.get(provider_id)

        results = rank_agents(
            q,
            published,
            trust_for=trust_for,
            tool_for=tool_for,
            limit=limit,
        )
        return {"query": q, "count": len(results), "agents": results}

    @application.get("/api/agents/{agent_id}")
    async def get_agent(agent_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        agent = (
            state.platform.agent(
                agent_id, str(user["user_id"]), workspace_id,
                include_archived=request.query_params.get("archived") == "1",
            )
            if authenticated
            else state.platform.agent(agent_id, public_only=True)
        )
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")
        owner_user_id = agent.pop("owner_user_id", None)
        agent_workspace_id = agent.pop("workspace_id", None)
        agent["owned_by_me"] = bool(
            authenticated
            and owner_user_id == str(user["user_id"])
            and agent_workspace_id == workspace_id
        )
        return {"agent": agent}

    @application.get("/api/external-agents")
    async def list_external_agents(request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view registered external agents.")
        return {"agents": services(request).platform.external_agents(workspace_id)}

    @application.post("/api/external-agents/message")
    async def send_external_agent_message(payload: ExternalAgentMessage, request: Request) -> dict[str, Any]:
        """Send a real A2A ``message/send`` task to a registered external agent.

        The agent must already be registered in this workspace.  Errors,
        rejections, malformed responses and timeouts are returned honestly;
        nothing is simulated.  Sends are auditable.
        """
        from app.agents.external_registry import EndpointRejected, assert_safe_endpoint_url, send_a2a_message

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to contact an external agent.")
        try:
            endpoint = assert_safe_endpoint_url(payload.endpoint.strip())
        except EndpointRejected as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        registered = next(
            (
                item
                for item in state.platform.external_agents(workspace_id)
                if item.get("endpoint_url") == endpoint
            ),
            None,
        )
        if not registered:
            raise HTTPException(status_code=404, detail="External agent not registered in this workspace.")

        result = await run_in_threadpool(
            send_a2a_message,
            endpoint,
            payload.message,
            rpc_url=str(registered.get("rpc_url") or endpoint),
            capability=_first_skill_name(registered),
            timeout=float(payload.timeout_seconds),
        )
        state.platform.audit(
            str(user["user_id"]),
            workspace_id,
            "agent.external_message",
            f"{endpoint}:{result.get('status', 'unknown')}",
        )
        return {"result": result, "agent": {"name": registered.get("name"), "endpoint_url": endpoint}}

    # --- OpenAPI specifications (integration E): definition != connection != tool ---

    def _api_spec_view(state: Any, row: dict[str, Any], user_id: str, *, with_operations: bool) -> dict[str, Any]:
        view = dict(row)
        view["credential_configured"] = state.platform.api_key_configured(user_id, f"openapi:{row['spec_id']}")
        ops = row.get("operations") or []
        view["operations_count"] = len(ops)
        if not with_operations:
            view.pop("operations", None)
        return view

    def _api_spec_or_404(state: Any, workspace_id: str, spec_id: str) -> dict[str, Any]:
        row = state.platform.api_spec(spec_id, workspace_id)
        if not row:
            raise HTTPException(status_code=404, detail="API specification not found in this workspace.")
        return row

    @application.get("/api/api-specs/search")
    async def search_api_specs(source: str, q: str, request: Request, limit: int = 10) -> dict[str, Any]:
        """Search APIs.guru / Jentic catalogs (server-side, SSRF-guarded fetch)."""
        from app import openapi_ingest

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to search API specifications.")
        limit = max(1, min(25, limit))

        def _search() -> list[dict[str, Any]]:
            if source == "apis-guru":
                return openapi_ingest.discover_apis_guru(q, limit, runtime_dir=state.settings.runtime_dir)
            if source == "jentic":
                return openapi_ingest.discover_jentic(q, limit)
            raise openapi_ingest.OpenApiError(f"Unknown catalog source {source!r}; use 'apis-guru' or 'jentic'.")

        try:
            results = await run_in_threadpool(_search)
        except openapi_ingest.OpenApiError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        return {"source": source, "query": q, "results": results}

    @application.post("/api/api-specs/import")
    async def import_api_spec(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Import + parse a spec DEFINITION. Never marks it connected."""
        from app import openapi_ingest
        from app.agents.external_registry import EndpointRejected

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to import an API specification.")
        user_id = str(user["user_id"])
        source = str(payload.get("source") or "url").strip()
        url = str(payload.get("url") or "").strip()
        ref = str(payload.get("ref") or "").strip()

        def _resolve_url() -> tuple[str, str, str]:
            # returns (spec_url, source, source_ref)
            if url:
                return url, "url", url
            if source == "apis-guru" and ref:
                listing = openapi_ingest._apis_guru_list(state.settings.runtime_dir)
                entry = listing.get(ref) or {}
                _preferred, version_entry = openapi_ingest._apis_guru_preferred(entry)
                spec_url = str(version_entry.get("swaggerUrl") or "")
                if not spec_url:
                    raise openapi_ingest.OpenApiError(f"APIs.guru entry {ref!r} has no specification URL.")
                return spec_url, "apis-guru", ref
            if source == "jentic" and ref:
                parts = [p for p in ref.split("/") if p]
                if len(parts) == 2:
                    version = openapi_ingest._jentic_first_version(parts[0], parts[1])
                    parts = [*parts, version]
                if len(parts) != 3:
                    raise openapi_ingest.OpenApiError("Jentic ref must be 'vendor/api' or 'vendor/api/version'.")
                spec_url = openapi_ingest._jentic_spec_url(parts[0], parts[1], parts[2])
                return spec_url, "jentic", "/".join(parts)
            raise openapi_ingest.OpenApiError("Provide a spec 'url', or a 'source' + 'ref' from search results.")

        def _fetch_and_parse() -> tuple[str, str, str, dict[str, Any]]:
            spec_url, src, src_ref = _resolve_url()
            document = openapi_ingest.fetch_spec_document(spec_url)
            return spec_url, src, src_ref, openapi_ingest.parse_spec(document)

        try:
            spec_url, src, src_ref, parsed = await run_in_threadpool(_fetch_and_parse)
        except EndpointRejected as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except openapi_ingest.OpenApiError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        row = state.platform.create_api_spec(
            spec_id=f"apispec_{secrets.token_hex(8)}",
            workspace_id=workspace_id,
            owner_user_id=user_id,
            source=src,
            source_ref=src_ref,
            spec_url=spec_url,
            title=parsed["title"],
            api_version=parsed["version"],
            description=parsed["description"],
            servers=parsed["servers"],
            security=parsed["security"],
            operations=parsed["operations"],
        )
        return {"spec": _api_spec_view(state, row, user_id, with_operations=True)}

    @application.get("/api/api-specs")
    async def list_api_specs(request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view API specifications.")
        rows = state.platform.api_specs(workspace_id)
        return {"specs": [_api_spec_view(state, row, str(user["user_id"]), with_operations=False) for row in rows]}

    @application.get("/api/api-specs/{spec_id}")
    async def get_api_spec(spec_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view this API specification.")
        row = _api_spec_or_404(state, workspace_id, spec_id)
        return {"spec": _api_spec_view(state, row, str(user["user_id"]), with_operations=True)}

    @application.delete("/api/api-specs/{spec_id}")
    async def delete_api_spec(spec_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to delete an API specification.")
        user_id = str(user["user_id"])
        row = _api_spec_or_404(state, workspace_id, spec_id)
        # Remove converted tools + providers first (no dangling registrations).
        from app.providers.openapi_tool import OPERATION_TOOL_PREFIX
        from app.providers.workspace_tool import unregister_workspace_tool

        for tool_row in state.platform.workspace_tools(workspace_id):
            op_id = str(tool_row.get("operation_tool_id") or "")
            if op_id.startswith(f"{OPERATION_TOOL_PREFIX}{spec_id}:"):
                unregister_workspace_tool(state.providers, state.graph, str(tool_row["tool_id"]))
                state.platform.delete_workspace_tool(str(tool_row["tool_id"]), workspace_id)
        provider_id = f"openapi-{spec_id}"
        state.providers.providers.pop(provider_id, None)
        for tid in [t for t, p in state.providers.providers_by_tool.items() if p.provider_id == provider_id]:
            state.providers.providers_by_tool.pop(tid, None)
            state.providers.validation.pop(tid, None)
        state.platform.delete_api_key(user_id, f"openapi:{spec_id}")
        if not state.platform.delete_api_spec(spec_id, workspace_id):
            raise HTTPException(status_code=404, detail="API specification not found in this workspace.")
        state.platform.audit(user_id, workspace_id, "apispec.deleted", spec_id)
        return {"deleted": spec_id}

    @application.post("/api/api-specs/{spec_id}/credential")
    async def save_api_spec_credential(spec_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Store the API credential encrypted (never returned). State unchanged."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to configure API credentials.")
        user_id = str(user["user_id"])
        row = _api_spec_or_404(state, workspace_id, spec_id)
        key = str(payload.get("key") or "")
        try:
            state.platform.set_api_key(user_id, f"openapi:{spec_id}", key)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"spec": _api_spec_view(state, row, user_id, with_operations=False)}

    async def _execute_spec_operation(
        state: Any, row: dict[str, Any], operation: dict[str, Any], params: dict[str, Any]
    ) -> dict[str, Any]:
        from app.openapi_ingest import OpenApiError, execute_operation
        from app.providers.openapi_tool import _default_client_factory

        api_key = state.platform.api_key_value(str(row["owner_user_id"]), f"openapi:{row['spec_id']}")
        client = _default_client_factory(20.0)
        try:
            async with client:
                return await execute_operation(
                    spec=row, operation=operation, params=dict(params), api_key=api_key, client=client
                )
        except OpenApiError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise OpenApiError(str(exc)) from exc

    @application.post("/api/api-specs/{spec_id}/validate")
    async def validate_api_spec(spec_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Probe one safe operation. Success -> state 'connected'; else stays 'imported'."""
        from app.openapi_ingest import OpenApiError, default_params_for, pick_validation_operation

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to validate an API connection.")
        user_id = str(user["user_id"])
        row = _api_spec_or_404(state, workspace_id, spec_id)
        operation = pick_validation_operation(row.get("operations") or [])
        if operation is None:
            raise HTTPException(status_code=400, detail="This specification has no operations to probe.")
        params = {**default_params_for(operation), **(payload.get("params") or {})}
        validation: dict[str, Any] = {
            "ok": False,
            "operation_id": operation["operation_id"],
            "params_used": params,
        }
        try:
            result = await _execute_spec_operation(state, row, operation, params)
            validation["status_code"] = result["status_code"]
            validation["ok"] = bool(result["ok"])
            if not result["ok"]:
                validation["error"] = f"Probe returned HTTP {result['status_code']}."
        except OpenApiError as exc:
            validation["error"] = str(exc)
        updated = state.platform.update_api_spec_state(
            spec_id, workspace_id, "connected" if validation["ok"] else "imported", validation
        )
        state.platform.audit(user_id, workspace_id, "apispec.validated", f"{spec_id}:{validation['ok']}")
        return {"spec": _api_spec_view(state, updated or row, user_id, with_operations=True)}

    @application.post("/api/api-specs/{spec_id}/execute")
    async def execute_api_spec_operation(spec_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Try one operation with params (outcomes returned as data, not HTTP errors)."""
        from app.openapi_ingest import OpenApiError

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to execute an API operation.")
        row = _api_spec_or_404(state, workspace_id, spec_id)
        operation_id = str(payload.get("operation_id") or "")
        operation = next(
            (op for op in row.get("operations") or [] if str(op.get("operation_id")) == operation_id), None
        )
        if operation is None:
            raise HTTPException(status_code=404, detail=f"Operation {operation_id!r} not in this specification.")
        params = payload.get("params") if isinstance(payload.get("params"), dict) else {}
        try:
            result = await _execute_spec_operation(state, row, operation, params)
        except OpenApiError as exc:
            return {"ok": False, "error": str(exc), "operation_id": operation_id}
        return {"ok": result["ok"], "status_code": result["status_code"], "data": result["data"],
                "operation_id": operation_id}

    @application.post("/api/api-specs/{spec_id}/operations/{operation_id}/tool")
    async def convert_operation_to_tool(
        spec_id: str, operation_id: str, payload: dict[str, Any], request: Request
    ) -> dict[str, Any]:
        """Convert a connected spec's operation into a workspace tool."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to create a tool from an API operation.")
        user_id = str(user["user_id"])
        row = _api_spec_or_404(state, workspace_id, spec_id)
        if row.get("state") != "connected":
            raise HTTPException(
                status_code=409,
                detail="Validate the API connection before converting an operation into a tool.",
            )
        operation = next(
            (op for op in row.get("operations") or [] if str(op.get("operation_id")) == operation_id), None
        )
        if operation is None:
            raise HTTPException(status_code=404, detail=f"Operation {operation_id!r} not in this specification.")
        from app.providers.openapi_tool import build_operation_provider, operation_tool_id
        from app.providers.workspace_tool import register_workspace_tool

        op_tool_id = operation_tool_id(spec_id, operation_id)
        if state.providers.by_tool(op_tool_id) is None:
            state.providers.register(build_operation_provider(state.providers, state.platform, row, operation))
        tool_row = state.platform.add_workspace_tool(
            tool_id=f"wst_{secrets.token_hex(6)}",
            owner_user_id=user_id,
            workspace_id=workspace_id,
            name=str(payload.get("name") or f"{row['title']} Â· {operation_id}"),
            description=str(payload.get("description") or ""),
            operation_tool_id=op_tool_id,
            default_params=payload.get("default_params") if isinstance(payload.get("default_params"), dict) else {},
        )
        if register_workspace_tool(state.providers, tool_row) is None:
            raise HTTPException(status_code=500, detail="Workspace tool registration failed.")
        return {"tool": tool_row}

    @application.post("/api/external-agents")
    async def register_external_agent(payload: ExternalAgentRegister, request: Request) -> dict[str, Any]:
        """Register an external A2A agent by endpoint URL.

        The endpoint is validated and probed before anything is stored: an
        unsafe URL is refused without being contacted, a missing Agent Card
        is refused, and a card without positive A2A evidence is stored only
        as *partially* verified.  Nothing is ever reported as verified
        without the endpoint proving it.
        """
        from app.agents.external_registry import EndpointRejected, verify_endpoint

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to register an external agent.")
        endpoint = payload.endpoint.strip()
        try:
            result = verify_endpoint(endpoint)
        except EndpointRejected as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not result.ok:
            failed = [check for check in result.checks if not check.passed]
            detail = failed[0].detail if failed else "The endpoint could not be verified."
            raise HTTPException(
                status_code=422,
                detail={"message": "This endpoint could not be registered.", "reason": detail},
            )
        listing = dict(result.listing)
        listing["card"] = listing.pop("card", {}) or {}
        stored = state.platform.upsert_external_agent(
            str(user["user_id"]), workspace_id, listing.get("endpoint") or endpoint, listing, result.as_dict()
        )
        state.platform.audit(
            str(user["user_id"]), workspace_id, "agent.external_registered", listing.get("endpoint") or endpoint
        )
        return {"agent": stored, "verification": result.as_dict()}

    @application.delete("/api/external-agents/{endpoint_path:path}")
    async def remove_external_agent(endpoint_path: str, request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage external agents.")
        # The path segment arrives percent-decoded; rebuild the URL form.
        endpoint = unquote(endpoint_path)
        if not services(request).platform.delete_external_agent(endpoint, workspace_id):
            raise HTTPException(status_code=404, detail="External agent not found in this workspace.")
        services(request).platform.audit(str(user["user_id"]), workspace_id, "agent.external_removed", endpoint)
        return {"removed": True, "endpoint": endpoint}

    @application.post("/api/agents/{agent_id}/publish")
    async def publish_agent(agent_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to publish an agent.")
        agent = state.platform.publish_agent(agent_id, str(user["user_id"]), workspace_id)
        if not agent:
            raise HTTPException(status_code=404, detail="Draft agent not found")
        return {"agent": agent}

    @application.get("/api/agents/{agent_id}/versions/compare")
    async def compare_agent_versions(agent_id: str, a: str = "", b: str = "", request: Request = None) -> dict[str, Any]:  # type: ignore[assignment]
        state = services(request)  # type: ignore[arg-type]
        user, workspace_id, authenticated = session_context(request)  # type: ignore[arg-type]
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to compare agent versions.")
        versions = state.platform.agent_versions(agent_id, str(user["user_id"]), workspace_id)
        if versions is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        by_id = {v["version_id"]: v for v in versions}
        va, vb = by_id.get(a), by_id.get(b)
        if not va or not vb:
            raise HTTPException(status_code=404, detail="One of the versions to compare was not found.")
        caps_a, caps_b = set(va["capabilities"]), set(vb["capabilities"])
        return {
            "a": va, "b": vb,
            "diff": {
                "capabilities_added": sorted(caps_b - caps_a),
                "capabilities_removed": sorted(caps_a - caps_b),
                "instructions_changed": va["instructions"] != vb["instructions"],
                "status_changed": va["status"] != vb["status"],
            },
        }

    @application.get("/api/agents/{agent_id}/versions")
    async def list_agent_versions(agent_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view agent versions.")
        versions = state.platform.agent_versions(agent_id, str(user["user_id"]), workspace_id)
        if versions is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        return {"agent_id": agent_id, "versions": versions}

    @application.get("/api/agents/{agent_id}/versions/{version_id}")
    async def get_agent_version(agent_id: str, version_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view this version.")
        versions = state.platform.agent_versions(agent_id, str(user["user_id"]), workspace_id)
        if versions is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        match = next((v for v in versions if v["version_id"] == version_id), None)
        if not match:
            raise HTTPException(status_code=404, detail="Version not found.")
        return {"version": match}

    @application.post("/api/agents/{agent_id}/versions/{version_id}/rollback")
    async def rollback_agent_version(agent_id: str, version_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to roll back an agent version.")
        try:
            agent = state.platform.rollback_agent_version(agent_id, version_id, str(user["user_id"]), workspace_id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        return {"agent": agent}

    @application.post("/api/agents/{agent_id}/install")
    async def install_agent(agent_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to add an agent to your workspace.")
        version_id = str(payload.get("version_id", "") or "")
        if not version_id:
            # Marketplace "Install" sends no version: resolve the latest
            # published version the caller may access (same gate as detail).
            current = state.platform.agent(agent_id, str(user["user_id"]), workspace_id)
            if not current or current.get("version_status") != "published":
                raise HTTPException(status_code=404, detail="Published agent version not found")
            version_id = str(current.get("version_id") or "")
        already = next(
            (
                item
                for item in state.platform.installations(str(user["user_id"]), workspace_id)
                if item.get("agent_id") == agent_id
            ),
            None,
        )
        installation = state.platform.install_agent(agent_id, version_id, str(user["user_id"]), workspace_id)
        if not installation:
            raise HTTPException(status_code=404, detail="Published agent version not found")
        state.platform.audit(
            str(user["user_id"]), workspace_id, "agent.install", f"{agent_id}:{installation.get('installation_id')}"
        )
        return {
            "installation": installation,
            "already_installed": already is not None,
            "created": already is None,
            "my_agents_path": "/my-agents",
        }

    def _visible_agent(state: Any, agent_id: str, user: dict[str, Any], workspace_id: str) -> dict[str, Any]:
        agent = state.platform.agent(agent_id, str(user["user_id"]), workspace_id, include_archived=True)
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")
        return agent

    @application.patch("/api/agents/{agent_id}")
    async def update_agent(agent_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to update an agent.")
        capability_ids: list[Any] | None = None
        if "capabilities" in payload:
            capability_ids = payload["capabilities"] if isinstance(payload["capabilities"], list) else []
            unknown = [str(item) for item in capability_ids if state.graph.get(str(item)) is None]
            if unknown:
                raise HTTPException(status_code=422, detail=f"Unknown service IDs: {', '.join(unknown[:5])}")
        try:
            agent = state.platform.update_agent(
                agent_id, str(user["user_id"]), workspace_id,
                name=str(payload["name"]) if "name" in payload else None,
                summary=str(payload["summary"]) if "summary" in payload else None,
                category=str(payload["category"]) if "category" in payload else None,
                visibility=str(payload["visibility"]) if "visibility" in payload else None,
                instructions=str(payload["instructions"]) if "instructions" in payload else None,
                capabilities=capability_ids,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not agent:
            raise HTTPException(status_code=404, detail="Agent not found")
        state.platform.audit(str(user["user_id"]), workspace_id, "agent.updated", agent_id)
        return {"agent": agent}

    @application.delete("/api/agents/{agent_id}")
    async def archive_agent(agent_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to archive an agent.")
        if not state.platform.archive_agent(agent_id, str(user["user_id"]), workspace_id):
            raise HTTPException(status_code=404, detail="Agent not found")
        state.platform.audit(str(user["user_id"]), workspace_id, "agent.archived", agent_id)
        return {"archived": True, "agent_id": agent_id}

    @application.post("/api/agents/{agent_id}/restore")
    async def restore_agent(agent_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to restore an agent.")
        if not state.platform.restore_agent(agent_id, str(user["user_id"]), workspace_id):
            raise HTTPException(status_code=404, detail="Archived agent not found")
        state.platform.audit(str(user["user_id"]), workspace_id, "agent.restored", agent_id)
        return {"restored": True, "agent_id": agent_id}

    @application.get("/api/agents/{agent_id}/readiness")
    async def agent_readiness(agent_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to validate an agent.")
        agent = _visible_agent(state, agent_id, user, workspace_id)
        issues: list[dict[str, Any]] = []
        missing = [field for field in ("name", "summary", "instructions") if not str(agent.get(field) or "").strip()]
        if missing:
            issues.append({"severity": "error", "code": "missing_definition", "message": f"Missing required definition fields: {', '.join(missing)}."})
        caps = [str(item) for item in (agent.get("capabilities") or [])]
        unresolved = [cid for cid in caps if state.graph.get(cid) is None]
        if unresolved:
            issues.append({"severity": "error", "code": "unresolved_capabilities", "message": f"{len(unresolved)} declared tool(s) are not in the catalogue: {', '.join(unresolved[:5])}."})
        if not caps:
            issues.append({"severity": "warning", "code": "no_capabilities", "message": "No tools attached â€” runs will have no provider tools available."})
        status_by_tool = {str(p["tool_id"]): p for p in state.providers.status()}
        degraded = [
            cid for cid in caps
            if ((status_by_tool.get(cid) or {}).get("health") or {}).get("health_score", 100) < 50
        ]
        if degraded:
            issues.append({"severity": "warning", "code": "degraded_tools", "message": f"Tool(s) below 50% health: {', '.join(degraded[:5])}."})
        published = agent.get("version_status") == "published"
        installation = next(
            (i for i in state.platform.installations(str(user["user_id"]), workspace_id) if i["agent_id"] == agent_id),
            None,
        )
        if not published:
            issues.append({"severity": "warning", "code": "not_published", "message": "Latest version is a draft â€” publish it before installing."})
        if not installation:
            issues.append({"severity": "warning", "code": "not_installed", "message": "Not installed in this workspace â€” install to execute it."})
        elif not installation.get("enabled"):
            issues.append({"severity": "warning", "code": "installation_disabled", "message": "Installed but disabled â€” enable it to execute."})
        checks = {
            "capabilities_total": len(caps),
            "capabilities_unresolved": unresolved,
            "degraded_tools": degraded,
            "published": published,
            "installed": installation is not None,
            "enabled": bool(installation and installation.get("enabled")),
            "archived": bool(agent.get("archived_at")),
        }
        ready = not any(issue["severity"] == "error" for issue in issues)
        return {"agent_id": agent_id, "ready": ready, "issues": issues, "checks": checks}

    def _agent_task_rows(state: Any, agent: dict[str, Any], user: dict[str, Any], workspace_id: str) -> list[Any]:
        # Attribution is recorded explicitly in the audit log at run time
        # ("agent.run" with detail "<agent_id>:<task_id>"). The legacy
        # composite-prompt prefix match is kept only for historical rows
        # created before installation runs stopped embedding purpose text
        # in the planner task.
        agent_id = str(agent.get("agent_id") or "")
        attributed: set[str] = set()
        try:
            for entry in state.platform.audit_log(str(user["user_id"]), workspace_id, limit=5000):
                detail = str(entry.get("detail") or "")
                if entry.get("action") == "agent.run" and detail.startswith(f"{agent_id}:"):
                    attributed.add(detail.split(":", 1)[1].strip())
        except Exception:
            attributed = set()
        prefix = f"Agent purpose: {agent.get('summary') or ''}"
        rows = state.traces.result_rows(limit=2000, owner_user_id=str(user["user_id"]), owner_workspace_id=workspace_id)
        matched = []
        for row in rows:
            text = row.get("task") if isinstance(row, dict) else getattr(row, "task", "")
            task_id = row.get("task_id") if isinstance(row, dict) else getattr(row, "task_id", "")
            if (task_id and str(task_id) in attributed) or (text and str(text).startswith(prefix)):
                matched.append(row)
        return matched

    @application.get("/api/agents/{agent_id}/runs")
    async def agent_runs(agent_id: str, request: Request, limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view agent executions.")
        agent = _visible_agent(state, agent_id, user, workspace_id)
        out: list[dict[str, Any]] = []
        for row in _agent_task_rows(state, agent, user, workspace_id):
            item = task_summary(row)
            text = str(item.get("task") or "")
            user_request = text.split("User request:")[-1].strip() if "User request:" in text else text
            answer = row.get("answer") if isinstance(row, dict) else getattr(row, "answer", None)
            out.append({
                "kind": "task", "task_id": item.get("task_id"), "status": item.get("status"),
                "created_at": item.get("created_at"), "duration_ms": item.get("duration_ms"),
                "input": user_request[:300], "output": str(answer or "")[:400] or None,
                "error": str(item.get("error") or "") or None,
            })
        user_id = str(user["user_id"])
        for wf in state.platform.workflow_graphs(user_id, workspace_id):
            for run in state.platform.workflow_runs(wf["workflow_id"], user_id, workspace_id, 50):
                detail = state.platform.workflow_run_detail(run["workflow_run_id"], user_id, workspace_id) or {}
                result = detail.get("result") or {}
                steps = result.get("steps", []) if isinstance(result, dict) else []
                for step in steps:
                    if step.get("agent") == agent.get("name"):
                        out.append({
                            "kind": "workflow-step", "workflow_run_id": run["workflow_run_id"],
                            "workflow_id": wf["workflow_id"], "step_id": step.get("step_id"),
                            "status": step.get("status"), "created_at": step.get("started_at"),
                            "duration_ms": step.get("duration_ms"), "input": str(detail.get("input_text") or "")[:300],
                            "output": str(step.get("answer") or "")[:400] or None,
                            "error": str(step.get("error") or "") or None,
                        })
        out.sort(key=lambda item: str(item.get("created_at") or ""), reverse=True)
        return {"runs": out[:limit], "count": len(out), "agent_id": agent_id}

    @application.get("/api/agents/{agent_id}/messages")
    async def agent_messages(agent_id: str, request: Request, limit: int = Query(default=100, ge=1, le=500)) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view agent communication.")
        agent = _visible_agent(state, agent_id, user, workspace_id)
        messages: list[dict[str, Any]] = []
        for row in _agent_task_rows(state, agent, user, workspace_id)[:20]:
            item = task_summary(row)
            task_id = item.get("task_id")
            for message in state.traces.messages(str(task_id)):
                excerpt = str(message.get("content") or message.get("message") or message.get("task") or message.get("body") or "")[:300]
                messages.append({
                    "task_id": task_id, "timestamp": message.get("timestamp"),
                    "sender": message.get("sender"), "recipient": message.get("recipient"),
                    "kind": message.get("kind"), "excerpt": excerpt,
                })
        messages.sort(key=lambda item: str(item.get("timestamp") or ""), reverse=True)
        return {"messages": messages[:limit], "count": len(messages), "agent_id": agent_id}

    @application.get("/api/installations")
    async def list_installations(request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view workspace agents.")
        return {"installations": services(request).platform.installations(str(user["user_id"]), workspace_id)}

    @application.patch("/api/installations/{installation_id}")
    async def update_installation(installation_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage workspace agents.")
        state = services(request)
        store = state.platform
        if "config" in payload:
            config = payload["config"]
            if not isinstance(config, dict):
                raise HTTPException(status_code=422, detail="Configuration must be an object.")
            allowed: dict[str, Any] = {}
            if "document_ids" in config:
                docs = config["document_ids"]
                if not isinstance(docs, list) or len(docs) > 20:
                    raise HTTPException(status_code=422, detail="Choose up to 20 knowledge sources.")
                for document_id in docs:
                    if not state.providers.document_store.can_access(str(document_id), str(user["user_id"]), workspace_id, authenticated):
                        raise HTTPException(status_code=404, detail="Selected knowledge source not found")
                allowed["document_ids"] = [str(item) for item in docs]
            if "collection_ids" in config:
                coll_ids = config["collection_ids"]
                if not isinstance(coll_ids, list) or len(coll_ids) > 20:
                    raise HTTPException(status_code=422, detail="Choose up to 20 knowledge collections.")
                allowed["collection_ids"] = [str(item) for item in coll_ids]
            if not store.set_installation_config(installation_id, workspace_id, allowed):
                raise HTTPException(status_code=404, detail="Installed agent not found")
            state.platform.audit(str(user["user_id"]), workspace_id, "agent.installation_configured", installation_id)
        if "enabled" in payload:
            if not store.set_installation_enabled(installation_id, workspace_id, bool(payload["enabled"])):
                raise HTTPException(status_code=404, detail="Installed agent not found")
        installation = next(
            (item for item in store.installations(str(user["user_id"]), workspace_id)
             if item["installation_id"] == installation_id),
            None,
        )
        if installation is None:
            raise HTTPException(status_code=404, detail="Installed agent not found")
        return {"installation": installation}

    @application.delete("/api/installations/{installation_id}")
    async def remove_installation(installation_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to remove a workspace agent.")
        state = services(request)
        removed = state.platform.remove_installation(installation_id, workspace_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Installed agent not found")
        state.platform.audit(
            str(user["user_id"]), workspace_id, "agent.installation_removed",
            f"{removed.get('agent_id')}:{installation_id}",
        )
        return {"removed": True, "installation_id": installation_id, "agent_id": removed.get("agent_id")}

    @application.post("/api/installations/{installation_id}/runs")
    async def run_installation(installation_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to run an installed agent.")
        installed = state.platform.installation(installation_id, workspace_id)
        if not installed or not installed.get("enabled"):
            raise HTTPException(status_code=404, detail="Active installed agent not found")
        task = str(payload.get("task", payload.get("input", ""))).strip()
        if len(task) < 3:
            raise HTTPException(status_code=422, detail="Describe what you want the agent to do.")
        if "document_ids" in payload:
            requested_documents = payload.get("document_ids", [])
        else:
            _cfg = installed.get("config") or {}
            requested_documents = list(_cfg.get("document_ids") or [])
            _col_ids = [str(c) for c in (_cfg.get("collection_ids") or [])]
            if _col_ids:
                for _doc in state.platform.collection_document_ids(workspace_id, _col_ids):
                    if _doc not in requested_documents:
                        requested_documents.append(_doc)
            # Agent-scoped knowledge memory: docs uploaded for this agent are
            # always in scope for its runs (still can_access-rechecked below).
            for _doc in state.providers.document_store.agent_document_ids(
                str(user["user_id"]), workspace_id, str(installed.get("agent_id") or "")
            ):
                if _doc not in requested_documents:
                    requested_documents.append(_doc)
        if not isinstance(requested_documents, list) or len(requested_documents) > 20:
            raise HTTPException(status_code=422, detail="Choose up to 20 knowledge sources.")
        for document_id in requested_documents:
            if not state.providers.document_store.can_access(
                str(document_id), str(user["user_id"]), workspace_id, authenticated
            ):
                raise HTTPException(status_code=404, detail="Selected knowledge source not found")
        # The user request alone is the planner intent. Agent purpose and
        # instructions are guidance recorded on the installation, not part of
        # the task text: concatenating them pollutes slot extraction (e.g. a
        # summary mentioning "named cities" would geocode that instead of
        # the city in the actual request). Same scoping as workflow nodes.
        _ws_token = set_current_workspace(workspace_id)
        try:
            result = await state.client.run(
                task,
                document_ids=[str(item) for item in requested_documents],
                allowed_tool_ids=installed["capabilities"],
            )
        finally:
            reset_current_workspace(_ws_token)
        _events = getattr(state, "events", None)
        if _events is not None:
            _events.publish(workspace_id, "task_completed" if result.status == "completed" else "task_failed", kind="TaskOutcome", task_id=result.task_id, status=result.status, duration_ms=result.duration_ms)
        state.traces.set_owner(result.task_id, str(user["user_id"]), workspace_id)
        state.platform.audit(
            str(user["user_id"]), workspace_id, "agent.run", f"{installed['agent_id']}:{result.task_id}"
        )
        return {"run": result.model_dump(mode="json")}

    @application.get("/api/approvals")
    async def list_approvals(request: Request) -> dict[str, Any]:
        """Workflow runs paused awaiting a human decision (approval queue)."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view pending approvals.")
        is_admin = state.platform.member_role(str(user["user_id"]), workspace_id) == "admin"
        pending = state.platform.pending_approvals(
            str(user["user_id"]), workspace_id, all_workspace=is_admin
        )
        return {"approvals": pending, "count": len(pending)}

    @application.post("/api/teams")
    async def create_team(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to create a team.")
        members = payload.get("members")
        if not isinstance(members, list):
            raise HTTPException(status_code=422, detail="members must be a list.")
        try:
            team = state.platform.create_team(
                str(user["user_id"]), workspace_id,
                str(payload.get("name") or ""), str(payload.get("description") or ""),
                str(payload.get("coordinator_agent_id") or ""), members,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"team": team}

    @application.get("/api/teams")
    async def list_teams(request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view teams.")
        teams = state.platform.list_teams(str(user["user_id"]), workspace_id)
        return {"teams": teams, "count": len(teams)}

    @application.get("/api/teams/{team_id}")
    async def get_team(team_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view this team.")
        team = state.platform.get_team(team_id, str(user["user_id"]), workspace_id)
        if not team:
            raise HTTPException(status_code=404, detail="Team not found.")
        return {"team": team}

    @application.delete("/api/teams/{team_id}")
    async def delete_team(team_id: str, request: Request) -> dict[str, Any]:
        """Owner-scoped team removal so a demo workspace can be reset cleanly."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to delete a team.")
        if not state.platform.remove_team(str(user["user_id"]), workspace_id, team_id):
            raise HTTPException(status_code=404, detail="Team not found.")
        return {"deleted": True, "team_id": team_id}

    @application.post("/api/coordinator/run")
    async def run_workflow_coordinator(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Run real specialist handoffs through the existing A2A Broker."""
        from uuid import uuid4

        from app.a2a import A2AMessage, A2ATask

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to run the workflow coordinator.")

        task = str(payload.get("task", payload.get("input", ""))).strip()
        if len(task) < 3:
            raise HTTPException(status_code=422, detail="Describe the multi-step task.")
        document_ids = payload.get("document_ids") or []
        if not isinstance(document_ids, list) or len(document_ids) > 20:
            raise HTTPException(status_code=422, detail="Choose up to 20 knowledge sources.")
        for document_id in document_ids:
            if not state.providers.document_store.can_access(
                str(document_id), str(user["user_id"]), workspace_id, authenticated
            ):
                raise HTTPException(status_code=404, detail="Selected knowledge source not found")

        subgoals, _warnings = await state.planner.decompose(task)
        broker = getattr(state, "broker", None)
        if broker is None:
            raise HTTPException(status_code=503, detail="A2A broker unavailable.")

        # --- Team mode: honor a stored team config (members + capabilities) ---
        team_id = str(payload.get("team_id") or "")
        team: dict[str, Any] | None = None
        team_members: list[dict[str, Any]] = []
        sender_name = "workflow-coordinator"
        if team_id:
            team = state.platform.get_team(team_id, str(user["user_id"]), workspace_id)
            if not team:
                raise HTTPException(status_code=404, detail="Team not found in this workspace.")
            from concurrent.futures import ThreadPoolExecutor

            from app.agents.agent_registry import AgentSpec

            for member in team.get("members") or []:
                agent_rec = state.platform.agent(str(member.get("agent_id")), str(user["user_id"]), workspace_id)
                caps = list((agent_rec or {}).get("capabilities") or [])
                slug = re.sub(r"[^a-z0-9]+", "-", str(member.get("name") or "agent").lower()).strip("-") or "agent"
                spec_name = f"{slug}-{str(member.get('agent_id'))[-4:]}"

                def _team_handler(p: dict[str, Any], _caps: list[str] = caps) -> dict[str, Any]:
                    task_text = str(p.get("task") or "")
                    if not task_text:
                        raise ValueError("task is required")

                    async def _run() -> dict[str, Any]:
                        result = await state.client.run(
                            task_text,
                            document_ids=[str(d) for d in (p.get("document_ids") or [])],
                            allowed_tool_ids=_caps,
                        )
                        return result.model_dump(mode="json")

                    with ThreadPoolExecutor(max_workers=1, thread_name_prefix="team-member") as pool:
                        return pool.submit(asyncio.run, _run()).result(timeout=300)

                broker.register_agent(
                    AgentSpec(spec_name, str(member.get("capability")), f"{member.get('role')} Â· {member.get('name')}", _team_handler)
                )
                team_members.append({
                    "spec_name": spec_name, "name": member.get("name"), "agent_id": member.get("agent_id"),
                    "role": member.get("role"), "capability": member.get("capability"), "capabilities": caps,
                })
            if team.get("coordinator_agent_id"):
                coord = state.platform.agent(str(team["coordinator_agent_id"]), str(user["user_id"]), workspace_id)
                if coord:
                    sender_name = re.sub(r"[^a-z0-9]+", "-", str(coord.get("name") or "").lower()).strip("-") or sender_name

        task_id = f"coord_{uuid4().hex[:16]}"
        handoffs: list[dict[str, Any]] = []
        answers: list[str] = []
        repo_candidates: list[dict[str, Any]] = []
        for subgoal in subgoals:
            recipient: str | None = None
            specialist_payload: dict[str, Any] = {"task": subgoal.description}
            matched_member = next((m for m in team_members if m["capability"] == subgoal.capability), None)
            if matched_member is not None:
                recipient = matched_member["spec_name"]
                specialist_payload["document_ids"] = [str(item) for item in document_ids]
            elif subgoal.capability in {"SearchRepositories", "SearchQuestions"}:
                recipient = "api-integration-agent"
                specialist_payload["task"] = subgoal.description
            elif subgoal.capability in {"SearchResearchPapers", "SearchNews"}:
                recipient = "research-agent"
                specialist_payload["task"] = subgoal.description
            elif subgoal.capability == "QueryStructuredData":
                recipient = "data-analyst-agent"
                # Pass the planner's question verbatim. Historical routing hacks
                # (splitting at " and " and keeping the last fragment, or swapping
                # in a fixed BS-AI question) mangled legitimate questions such as
                # "â€¦students per program â€¦ and state the phrase X", which the
                # specialist then could not decompose â†’ task failed.
                data_question = str(subgoal.slots.get("question") or subgoal.description)
                specialist_payload["task"] = data_question
            elif subgoal.capability == "AnswerFromDocument":
                recipient = "document-intelligence-agent"
                specialist_payload["task"] = subgoal.description
                specialist_payload["document_ids"] = [str(item) for item in document_ids]
            if recipient is None:
                continue

            route = broker.route(
                A2ATask(
                    id=task_id,
                    capability=subgoal.capability,
                    sender=sender_name,
                    recipient=recipient,
                    payload=specialist_payload,
                )
            )
            message_payload = route.payload if isinstance(route.payload, dict) else {}
            nested = message_payload.get("result") if isinstance(message_payload.get("result"), dict) else {}
            answer = nested.get("answer") if isinstance(nested, dict) else None
            if not answer and isinstance(nested, dict):
                answer = nested.get("data")
            handoff = {
                "subgoal_id": subgoal.id,
                "capability": subgoal.capability,
                "recipient": recipient,
                "kind": route.kind,
                "status": str(nested.get("status") or ("failed" if route.kind == "error" else "completed")),
                "answer": str(answer) if answer is not None else "",
            }
            handoffs.append(handoff)
            if matched_member is not None:
                handoff["member_agent_id"] = matched_member["agent_id"]
                handoff["member_name"] = matched_member["name"]
                handoff["role"] = matched_member["role"]
            if route.kind == "error":
                handoffs[-1]["error"] = str(message_payload.get("error") or "Specialist failed")
            elif answer:
                answers.append(str(answer))
            # Collect structured repository evidence for the combined
            # recommendation (specialist results carry their executed plan).
            plan_obj = nested.get("plan") if isinstance(nested, dict) else None
            for step in (plan_obj or {}).get("steps") or []:
                for repo in ((step.get("output") or {}).get("repositories") or []):
                    if isinstance(repo, dict) and repo.get("name"):
                        repo_candidates.append(repo)

        for message in broker.history(task_id):
            state.traces.log_message(message, task_id=task_id)

        from app.schemas import TaskStatus

        succeeded = bool(handoffs) and all(
            handoff.get("kind") != "error" and handoff.get("status") in {"completed", "success"}
            for handoff in handoffs
        )
        if succeeded:
            final_status = TaskStatus.completed
        elif answers:
            # Some specialists produced usable findings while others failed:
            # partial completion preserves those findings honestly.
            final_status = TaskStatus.partial
        else:
            final_status = TaskStatus.failed
        # Combined synthesis over the real specialist outputs: one merged
        # eight-section answer (see ``app.agents.synthesis``).  Repository
        # metadata collected from the plans is added as one more contribution,
        # so the combined recommendation is bound to evidence.
        from app.agents.synthesis import build_synthesis, contributions_from_handoffs

        contributions = contributions_from_handoffs(handoffs)
        if repo_candidates and re.search(r"\b(recommend|suitable|best|compare|comparison)\b", task, re.I):
            rec = state.client._recommend_repository(repo_candidates, task)
            if rec:
                contributions.append(
                    {"role": "external", "agent": "repository comparison", "answer": rec, "status": "completed"}
                )
        synthesis_llm = getattr(getattr(state.client, "planner", None), "llm", None)
        synthesis = build_synthesis(task, contributions, llm=synthesis_llm)
        combined_answer = str(synthesis["answer"]) or "No specialist produced a usable answer."
        state.traces.save_result(
            TaskResult(
                task_id=task_id,
                task=task,
                status=final_status,
                answer=combined_answer,
                subgoals=subgoals,
                warnings=[
                    f"Final answer synthesized over {len(handoffs)} specialist handoff(s) "
                    f"({synthesis['mode']})."
                ],
                mode="live",
                reasoning_mode="a2a",
            )
        )
        state.traces.set_owner(task_id, str(user["user_id"]), workspace_id)
        state.platform.audit(
            str(user["user_id"]),
            workspace_id,
            "coordinator.run",
            f"{task_id}:{len(handoffs)} handoff(s)" + (f" team:{team_id}" if team_id else ""),
        )
        _events = getattr(state, "events", None)
        if _events is not None:
            _events.publish(
                workspace_id,
                "task_completed" if succeeded else "task_failed",
                kind="TaskOutcome",
                task_id=task_id,
                status=final_status.value,
            )

        return {
            "task_id": task_id,
            "team_id": team_id or None,
            "team_name": (team or {}).get("name"),
            "status": final_status.value,
            "answer": combined_answer,
            "final_answer": combined_answer,
            "synthesis": {
                "mode": synthesis["mode"],
                "sections": synthesis["sections"],
                "sources": synthesis["sources"],
                "limitations": synthesis["limitations"],
            },
            "subgoals": [item.model_dump(mode="json") for item in subgoals],
            "handoffs": handoffs,
            "messages": [
                message.model_dump(mode="json")
                for message in broker.history(task_id)
            ],
        }

    @application.post("/api/agents/{name}/run")
    async def run_agent(name: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Retired legacy endpoint.

        The in-memory registry handlers returned canned payloads and reported
        ``status: "success"`` without executing anything. Real execution is the
        bounded, access-checked installation path below.
        """
        raise HTTPException(
            status_code=410,
            detail="Use POST /api/installations/{installation_id}/runs for real, access-checked agent execution.",
        )

    @application.get("/api/scheduled-runs")
    async def scheduled_runs_list(request: Request) -> dict[str, Any]:
        raise HTTPException(status_code=410, detail="Use the workspace-scoped /api/schedules endpoint.")

    @application.post("/api/scheduled-runs")
    async def scheduled_runs_create(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        raise HTTPException(status_code=410, detail="Use the workspace-scoped /api/schedules endpoint.")

    @application.delete("/api/scheduled-runs/{run_id}")
    async def scheduled_runs_delete(run_id: str, request: Request) -> dict[str, Any]:
        raise HTTPException(status_code=410, detail="Use the workspace-scoped /api/schedules endpoint.")

    @application.post("/api/scheduled-runs/{run_id}/run")
    async def scheduled_runs_run(run_id: str, request: Request) -> dict[str, Any]:
        raise HTTPException(status_code=410, detail="Use the workspace-scoped /api/schedules endpoint.")

    @application.get("/api/admin/export")
    async def admin_export(request: Request) -> dict[str, Any]:
        state = services(request)
        return {
            "exported_at": datetime.now(UTC).isoformat(),
            "tasks": state.traces.list_results(limit=1000),
            "providers": state.providers.status(),
            "tools": [tool.model_dump(mode="json") for tool in state.graph.all()],
            "trust": state.trust.all(),
            "scheduled_runs": state.scheduled_runs.list() if state.scheduled_runs else [],
            "webhooks": state.webhooks.list(),
            "mode": "offline" if state.settings.offline_mode else "live",
        }

    @application.post("/api/admin/import")
    async def admin_import(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        imported = 0
        for run in payload.get("scheduled_runs", []) if isinstance(payload.get("scheduled_runs"), list) else []:
            if not isinstance(run, dict) or not run.get("task"):
                continue
            if state.scheduled_runs is not None:
                state.scheduled_runs.create(
                    str(run["task"]),
                    int(run.get("interval_seconds", 3600)),
                    bool(run.get("enabled", True)),
                )
                imported += 1
        return {"imported_scheduled_runs": imported}

    @application.get("/api/tools")
    async def tools(request: Request) -> dict[str, Any]:
        state = services(request)
        from app.providers.workspace_tool import WorkspaceToolProvider

        trust_rows = {item["provider_id"]: item for item in state.trust.all()}
        payload = []
        for tool in state.graph.all():
            data = tool.model_dump(mode="json")
            data["trust"] = trust_rows.get(tool.provider_id, {}).get("score", 0.5)
            data["demoted"] = trust_rows.get(tool.provider_id, {}).get("demoted", False)
            data["breaker"] = state.breakers.state(state.breakers.link_key("client", tool.provider_id)).value
            data["validation"] = state.providers.validation.get(tool.id, [])
            data["auditor_tool_id"] = state.auditor.catalog_tool_id(tool.id) or ""
            data["workspace_tool"] = isinstance(state.providers.by_tool(tool.id), WorkspaceToolProvider)
            payload.append(data)
        return {"tools": payload, "count": len(payload)}

    @application.post("/api/tools/{tool_id}/invoke")
    async def invoke_tool(tool_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Execute a registered tool with caller-supplied parameters.

        Runs through the provider's normal call path so caching, offline
        fixtures, circuit breakers and honest source labelling behave exactly
        as they do during agent runs. The response reports what actually
        happened â€” status, source, warnings and latency â€” never an assumed
        success.
        """
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to run a tool.")
        tool = state.graph.get(tool_id)
        if tool is None:
            raise HTTPException(status_code=404, detail="Tool not found")
        provider = state.providers.by_tool(tool_id)
        if provider is None:
            raise HTTPException(
                status_code=409,
                detail="This tool has no executable provider attached and cannot run.",
            )
        raw = payload.get("params") if isinstance(payload.get("params"), dict) else payload
        params = {str(key): value for key, value in (raw or {}).items() if key != "params"}
        response = await provider.call(params, correlation_id=f"playground:{tool_id}")
        state.platform.audit(
            str(user["user_id"]), workspace_id, "tool.invoked", f"{tool_id}:{response.status}"
        )
        return {
            "tool_id": tool_id,
            "provider_id": tool.provider_id,
            "status": response.status,
            "data": response.data,
            "error": response.error,
            "latency_ms": response.latency_ms,
            "cached": response.cached,
            "source": response.source,
            "warning": response.warning,
            "schema_valid": response.schema_valid,
            "schema_errors": response.schema_errors,
            "mode": provider.status().get("mode", ""),
        }

    @application.post("/api/tools/custom")
    async def create_custom_tool(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Create an executable workspace tool that wraps an existing operation."""
        from app.providers.workspace_tool import register_workspace_tool

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to create a tool.")
        name = str(payload.get("name") or "").strip()
        operation_tool_id = str(payload.get("operation_tool_id") or "").strip()
        description = str(payload.get("description") or "").strip()
        if not name or len(name) > 80:
            raise HTTPException(status_code=422, detail="Provide a tool name (1-80 characters).")
        operation = state.graph.get(operation_tool_id)
        if operation is None:
            raise HTTPException(status_code=404, detail="Operation tool not found")
        if state.providers.by_tool(operation_tool_id) is None:
            raise HTTPException(
                status_code=409,
                detail="That operation has no executable provider, so a tool wrapping it could not run.",
            )
        defaults = payload.get("default_params")
        if defaults is not None and not isinstance(defaults, dict):
            raise HTTPException(status_code=422, detail="default_params must be an object.")
        tool_id = f"wst_{secrets.token_hex(6)}"
        row = state.platform.add_workspace_tool(
            tool_id=tool_id,
            owner_user_id=str(user["user_id"]),
            workspace_id=workspace_id,
            name=name,
            description=description,
            operation_tool_id=operation_tool_id,
            default_params=defaults or {},
        )
        provider = register_workspace_tool(state.providers, row)
        if provider is None:
            state.platform.delete_workspace_tool(tool_id, workspace_id)
            raise HTTPException(
                status_code=409,
                detail="The wrapped operation is not executable right now; the tool was not created.",
            )
        # The retriever index is built at startup; a tool created at runtime must
        # enter it or discovery/planning will never see the tool.
        state.retriever.rebuild()
        return {
            "tool": provider.spec.model_dump(mode="json"),
            "workspace_tool": True,
            "operation_tool_id": operation_tool_id,
        }

    @application.delete("/api/tools/custom/{tool_id}")
    async def delete_custom_tool(tool_id: str, request: Request) -> dict[str, Any]:
        from app.providers.workspace_tool import unregister_workspace_tool

        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to delete a tool.")
        row = state.platform.workspace_tool(tool_id)
        if row is None:
            raise HTTPException(status_code=404, detail="Workspace tool not found")
        if str(row.get("workspace_id")) != workspace_id:
            raise HTTPException(status_code=403, detail="This tool belongs to another workspace.")
        state.platform.delete_workspace_tool(tool_id, workspace_id)
        unregister_workspace_tool(state.providers, state.graph, tool_id)
        state.retriever.rebuild()
        state.platform.audit(str(user["user_id"]), workspace_id, "tool.deleted", tool_id)
        return {"status": "deleted", "tool_id": tool_id}

    @application.get("/api/public/services")
    async def public_services(
        request: Request,
        q: str = Query(default="", max_length=200),
        capability: str = Query(default="", max_length=100),
    ) -> dict[str, Any]:
        """Public catalogue records with trust state and linked evidence sources."""
        state = services(request)
        query = q.casefold().strip()
        capability_filter = capability.casefold().strip()
        trust_rows = {item["provider_id"]: item for item in state.trust.all()}
        auditor_mapped = {item.get("app_tool_id") for item in state.auditor.overview().get("mappings", [])}
        discovered_providers = {
            provider.tool_id: provider for provider in (state.discovery.all() if state.discovery else [])
        }
        records = []
        for tool in state.graph.all():
            item = tool.model_dump(mode="json")
            if capability_filter and tool.capability.casefold() != capability_filter:
                continue
            if query and query not in tool.search_text.casefold():
                continue
            labels = [
                str(claim.label.value if hasattr(claim.label, "value") else claim.label)
                for claim in tool.claims
                if claim.label
            ]
            discovery_record = discovered_providers.get(tool.id)
            discovery_notes = discovery_record.verification_notes if discovery_record else []
            pipeline_reviewed = bool(
                discovery_record
                and discovery_record.state == "verified"
                and discovery_notes
                and not any("pending" in note.casefold() or "skipped" in note.casefold() for note in discovery_notes)
            )
            if "Contradicted" in labels:
                verification_status = "Needs review"
            elif pipeline_reviewed:
                verification_status = "Pipeline reviewed"
            elif tool.id in auditor_mapped:
                verification_status = "Mapped Â· check available"
            elif labels:
                verification_status = "Provider claims recorded"
            else:
                verification_status = "Not checked"
            evidence_sources = []
            if tool.spec_url:
                evidence_sources.append({"kind": "OpenAPI specification", "url": tool.spec_url})
            if tool.docs_url:
                evidence_sources.append({"kind": "Provider documentation", "url": tool.docs_url})
            if tool.base_url and tool.base_url not in {source["url"] for source in evidence_sources}:
                evidence_sources.append({"kind": "Service endpoint", "url": tool.base_url})
            trust = trust_rows.get(tool.provider_id, {})
            breaker = state.breakers.state(state.breakers.link_key("client", tool.provider_id)).value
            item.update(
                {
                    "trust": trust.get("score", 0.5),
                    "demoted": trust.get("demoted", False),
                    "breaker": breaker,
                    "auditor_tool_id": state.auditor.catalog_tool_id(tool.id) or "",
                    "verification_status": verification_status,
                    "recommendable": (
                        verification_status == "Pipeline reviewed"
                        and not trust.get("demoted", False)
                        and breaker == "closed"
                        and bool(tool.is_executable)
                    ),
                    "verification_basis": (
                        "Automated mapping and Auditor checks passed; review details are listed below."
                        if verification_status == "Pipeline reviewed"
                        else "Provider-submitted claims are not independent verification."
                        if labels
                        else "No independent verification record is available."
                    ),
                    "evidence_sources": evidence_sources,
                    "evidence_claims": [claim.model_dump(mode="json") for claim in tool.claims],
                    "verification_checks": discovery_notes,
                }
            )
            records.append(item)
        records.sort(key=lambda item: (not item["recommendable"], -float(item["trust"]), item["name"].casefold()))
        return {"services": records, "count": len(records), "catalogue": "public"}

    @application.get("/api/public/workflows")
    async def public_workflows(
        goal: str = Query(default="", max_length=40),
        q: str = Query(default="", max_length=200),
    ) -> dict[str, Any]:
        """Curated read-only task workflows visitors can run from examples."""
        workflows = list_public_workflows(goal, q)
        return {"workflows": workflows, "count": len(workflows), "catalogue": "public"}

    @application.get("/api/tools/{tool_id}/preview.svg")
    async def tool_preview(tool_id: str, request: Request) -> Response:
        state = services(request)
        tool = state.graph.get(tool_id)
        if tool is None:
            raise HTTPException(status_code=404, detail="Tool not found")
        trust = state.trust.get(tool.provider_id)
        return Response(
            tool_preview_svg(
                tool.name,
                tool.capability,
                tool.provider_id,
                float(trust.get("score", 0.5)),
                "paused" if trust.get("demoted") else "healthy",
            ),
            media_type="image/svg+xml",
            headers={"Cache-Control": "public, max-age=3600"},
        )

    @application.get("/api/discovery/candidates")
    async def discovery_candidates(request: Request) -> dict[str, Any]:
        state = services(request)
        installed = {tool.id for tool in state.graph.all()}
        payload = [
            {
                "id": provider.tool_id,
                "name": provider.name,
                "provider_id": provider.provider_id,
                "description": provider.description,
                "capabilities": provider.capabilities,
                "base_url": provider.base_url,
                "state": provider.state,
                "endpoint_count": len(provider.endpoints),
                "installed": provider.tool_id in installed,
                "duplicate_of": provider.duplicate_of,
            }
            for provider in (state.discovery.all() if state.discovery else [])
        ]
        return {"candidates": payload, "count": len(payload)}

    @application.post("/api/discovery/sync")
    async def discovery_sync(
        request: Request,
        limit: int = Query(default=25, ge=1, le=250),
    ) -> dict[str, Any]:
        state = services(request)
        if state.discovery is None:
            raise HTTPException(status_code=503, detail="API discovery is unavailable")
        existing = [tool.model_dump(mode="json") for tool in state.graph.all()]
        existing.extend(
            {"id": item.tool_id, "name": item.name, "provider_id": item.provider_id, "base_url": item.base_url}
            for item in state.discovery.all()
        )
        discovered = await run_in_threadpool(
            state.discovery._service.run_discovery,
            [{"type": "apis-guru"}],
            existing,
            limit,
        )
        staged = []
        for provider in discovered:
            provider = state.discovery._service.stage(provider)
            state.discovery.register(provider)
            staged.append(provider)
        return {
            "discovered": len(discovered),
            "staged": len(staged),
            "candidates": [
                {
                    "tool_id": item.tool_id,
                    "name": item.name,
                    "base_url": item.base_url,
                    "state": item.state,
                    "endpoint_count": len(item.endpoints),
                }
                for item in staged
            ],
            "count": len(staged),
        }

    @application.post("/api/discovery/add")
    async def discovery_add(payload: DiscoveryAddInput, request: Request) -> dict[str, Any]:
        raise HTTPException(
            status_code=410,
            detail=(
                "Direct API registration is disabled. Submit an OpenAPI URL through autodiscovery; "
                "execution is gated on mapping and verification."
            ),
        )

    @application.post("/api/tasks", response_model=TaskResult)
    async def run_task(payload: TaskInput, request: Request, background_tasks: BackgroundTasks) -> TaskResult:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        document_ids = list(
            dict.fromkeys([*payload.document_ids, *([payload.document_id] if payload.document_id else [])])
        )
        if len(document_ids) > 20:
            raise HTTPException(status_code=422, detail="A task can use at most 20 knowledge sources")
        missing_documents = [
            document_id
            for document_id in document_ids
            if not state.providers.document_store.can_access(
                document_id, str(user["user_id"]), workspace_id, authenticated
            )
        ]
        if missing_documents:
            raise HTTPException(
                status_code=404, detail={"message": "Knowledge source not found", "ids": missing_documents}
            )
        follow_up_result = None
        if payload.follow_up_task_id:
            follow_up_result = state.traces.get_result(
                payload.follow_up_task_id, str(user["user_id"]), workspace_id
            )
            if follow_up_result is None:
                raise HTTPException(
                    status_code=404, detail={"message": "Previous execution not found in this workspace"}
                )
        _ws_token = set_current_workspace(workspace_id)
        try:
            result = await state.client.run(
                payload.task,
                document_ids=document_ids,
                reasoning_mode=payload.reasoning_mode,
                reasoning_pattern=getattr(payload, 'reasoning_pattern', None),
                follow_up_result=follow_up_result,
            )
        finally:
            reset_current_workspace(_ws_token)
        # Ownership must be committed before signalling completion: the
        # dashboard's live-follow handler fetches task messages as soon as
        # the completion event arrives, and would otherwise race this update
        # and receive a spurious 404.
        state.traces.set_owner(result.task_id, str(user["user_id"]), workspace_id)
        _events = getattr(state, "events", None)
        if _events is not None:
            _events.publish(workspace_id, "task_completed" if result.status == "completed" else "task_failed", kind="TaskOutcome", task_id=result.task_id, status=result.status, duration_ms=result.duration_ms)
        state.platform.audit(str(user["user_id"]), workspace_id, "task.completed", result.task_id)
        if state.platform.settings(str(user["user_id"])).get("notifications", True):
            state.platform.notify(
                str(user["user_id"]),
                workspace_id,
                "Task finished" if result.status == "completed" else "Task needs attention",
                f"{result.task[:100]} - {result.status}",
                "success" if result.status == "completed" else "warning",
            )
        hooks = state.platform.webhooks(str(user["user_id"]), workspace_id, include_secret=True)
        if hooks:
            background_tasks.add_task(
                _deliver_webhooks,
                hooks,
                "task.completed" if result.status == "completed" else "task.failed",
                {
                    "task_id": result.task_id,
                    "task": result.task,
                    "status": result.status,
                    "answer": result.answer,
                },
            )
        return result

    @application.post("/api/tasks/{task_id}/feedback")
    async def task_feedback(task_id: str, payload: TaskFeedbackInput, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        if state.traces.get_result(task_id, str(user["user_id"]), workspace_id) is None:
            raise HTTPException(status_code=404, detail="Task result not found")
        feedback = state.platform.record_task_feedback(
            task_id, str(user["user_id"]), workspace_id, payload.useful
        )
        return {"feedback": feedback}

    @application.get("/api/public/outcomes")
    async def public_outcomes(request: Request) -> dict[str, Any]:
        """Installation-level outcome metrics.

        Only outcomes an owner chose to publish are aggregated: a task counts
        once it has been explicitly shared, and ratings count only on those
        shared tasks. Other users' private activity is never rolled up here.
        """
        state = services(request)
        shared = state.platform.shared_task_ids()
        rows = state.traces.result_rows(limit=5000)
        completed = sum(
            1 for row in rows if row.get("status") == "completed" and str(row.get("task_id")) in shared
        )
        return {"tasks_completed": completed, **state.platform.feedback_summary()}

    @application.get("/api/executions/events")
    async def execution_events(request: Request):
        """Workspace-scoped SSE stream of execution events (replay + live)."""
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to stream execution events.")
        hub = services(request).events
        if hub is None:
            raise HTTPException(status_code=503, detail="Execution event stream unavailable.")
        try:
            last_id = int(request.headers.get("last-event-id") or request.query_params.get("last") or 0)
        except ValueError:
            last_id = 0
        queue = hub.subscribe(workspace_id)

        def _pack(event: dict[str, Any]) -> str:
            return f"id: {event['id']}\nevent: {event['type']}\ndata: {json.dumps(event, default=str)}\n\n"

        async def gen():
            try:
                for event in hub.replay(workspace_id, last_id):
                    yield _pack(event)
                yield ": connected\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                    except asyncio.TimeoutError:
                        yield ": ping\n\n"
                        continue
                    yield _pack(event)
            finally:
                hub.unsubscribe(workspace_id, queue)

        return StreamingResponse(
            gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @application.get("/api/tasks/recent")
    async def recent_tasks(
        request: Request,
        limit: int = Query(default=15, ge=1, le=100),
        offset: int = Query(default=0, ge=0),
        q: str = Query(default="", max_length=200),
        status: str = Query(default="", max_length=40),
        capability: str = Query(default="", max_length=80),
        date_from: str = Query(default="", max_length=40),
        date_to: str = Query(default="", max_length=40),
    ) -> dict[str, Any]:
        user, workspace_id, _ = session_context(request)
        rows = services(request).traces.result_rows(
            limit=2000, owner_user_id=str(user["user_id"]), owner_workspace_id=workspace_id
        )
        query = q.strip().lower()
        summaries = []
        for row in rows:
            item = task_summary(row)
            if query and query not in str(item["task"]).lower() and query not in str(item["task_id"]).lower():
                continue
            if status and item["status"] != status:
                continue
            if capability and capability not in item["capabilities"] and capability not in item["tools"]:
                continue
            created = str(item["created_at"] or "")
            if date_from and created[:10] < date_from:
                continue
            if date_to and created[:10] > date_to:
                continue
            summaries.append(item)
        return {
            "tasks": summaries[offset : offset + limit],
            "total": len(summaries),
            "offset": offset,
            "limit": limit,
        }

    @application.post("/api/tasks/{task_id}/share")
    async def share_task(task_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        if state.traces.get_result(task_id, str(user["user_id"]), workspace_id) is None:
            raise HTTPException(status_code=404, detail="Task not found")
        token = state.platform.share(task_id)
        state.platform.audit(str(user["user_id"]), workspace_id, "task.shared", task_id)
        base = state.settings.share_base_url or str(request.base_url).rstrip("/")
        return {"token": token, "url": f"{base}/share/{token}"}

    @application.get("/api/tasks/{task_id}/export")
    async def export_task(task_id: str, request: Request, format: str = Query(default="json")) -> Response:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        result = state.traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Task not found")
        if format not in {"json", "csv", "md", "pdf"}:
            raise HTTPException(status_code=400, detail="Choose json, csv, md or pdf")
        content, media_type, filename = _export_task(result, format)
        return Response(
            content=content,
            media_type=media_type,
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )

    @application.get("/api/tasks/{task_id}", response_model=TaskResult)
    async def get_task(task_id: str, request: Request) -> TaskResult:
        user, workspace_id, _ = session_context(request)
        result = services(request).traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Task not found")
        result.trace = services(request).traces.events(task_id)
        return result

    @application.get("/api/tasks/{task_id}/messages")
    async def task_messages(task_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        result = state.traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if result is None:
            # A record exists but belongs to somebody else: never expose it.
            # ``owner()`` is None only while no result row has been written yet.
            if state.traces.owner(task_id) is not None:
                raise HTTPException(status_code=404, detail="Task not found")
            # Coordinator runs log messages before the result row exists; those
            # ids are unguessable uuids, so the caller who started the run can
            # read its in-flight messages (fixes the transient 404, D-02).
            in_flight = state.traces.messages(task_id)
            if in_flight:
                return {"messages": in_flight}
            raise HTTPException(status_code=404, detail="Task not found")
        return {"messages": state.traces.messages(task_id)}

    @application.post("/api/tasks/{task_id}/rerun")
    async def rerun_task(task_id: str, request: Request) -> dict[str, Any]:
        """Replay a stored task as a NEW task (original preserved)."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to rerun a task.")
        original = state.traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if original is None:
            raise HTTPException(status_code=404, detail="Task not found")
        _token = set_current_workspace(workspace_id)
        try:
            result = await state.client.run(str(original.task))
        finally:
            reset_current_workspace(_token)
        state.traces.set_owner(result.task_id, str(user["user_id"]), workspace_id)
        state.platform.audit(str(user["user_id"]), workspace_id, "task.rerun", f"{task_id}->{result.task_id}")
        return {"run": result.model_dump(mode="json"), "rerun_of": task_id}

    @application.delete("/api/tasks/{task_id}")
    async def delete_task(task_id: str, request: Request) -> dict[str, Any]:
        """Owner-scoped purge of task memory (result + messages + trace events)."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to delete a task.")
        removed = state.traces.delete_result(task_id, str(user["user_id"]), workspace_id)
        if not removed:
            raise HTTPException(status_code=404, detail="Task not found")
        state.platform.audit(str(user["user_id"]), workspace_id, "task.deleted", task_id)
        return {"deleted": True, "task_id": task_id}

    @application.get("/api/monitoring")
    async def monitoring(request: Request) -> dict[str, Any]:
        return services(request).monitoring()

    @application.get("/api/auditor")
    async def auditor_overview(request: Request) -> dict[str, Any]:
        return services(request).auditor.overview()

    @application.get("/api/auditor/trust")
    async def auditor_trust(request: Request) -> dict[str, Any]:
        return services(request).auditor.trust_payload()

    @application.post("/api/auditor/verify/{tool_id}")
    async def auditor_verify(
        tool_id: str,
        request: Request,
        live: bool = Query(default=False),
    ) -> dict[str, Any]:
        state = services(request)
        try:
            return await run_in_threadpool(
                state.auditor.verify_tool,
                tool_id,
                force_live=live,
            )
        except KeyError as exc:
            # A real catalogue tool with no auditor entry is honestly
            # "not audited" (200), not a missing resource: the Verify
            # buttons are shown for every tool. Truly unknown IDs stay 404.
            if state.providers.by_tool(tool_id) is not None:
                return {
                    "tool_id": tool_id,
                    "verified": False,
                    "status": "not_audited",
                    "assessments": [],
                    "detail": "Auditor has no catalogue entry for this tool; no claims to verify.",
                }
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.post("/api/auditor/monitor/{tool_id}")
    async def auditor_monitor(
        tool_id: str,
        request: Request,
        live: bool = Query(default=False),
        establish_baseline: bool = Query(default=False),
    ) -> dict[str, Any]:
        try:
            return await run_in_threadpool(
                services(request).auditor.monitor_tool,
                tool_id,
                force_live=live,
                establish_baseline=establish_baseline,
            )
        except KeyError as exc:
            if services(request).providers.by_tool(tool_id) is not None:
                return {
                    "tool_id": tool_id,
                    "verified": False,
                    "status": "not_audited",
                    "assessments": [],
                    "detail": "Auditor has no catalogue entry for this tool; no claims to monitor.",
                }
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.get("/api/trust/{provider_id}")
    async def trust_detail(provider_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        return {
            "state": state.trust.get(provider_id),
            "history": state.trust.history(provider_id),
            "replay": state.trust.replay(provider_id),
        }

    @application.post("/api/demo/fail-next/{tool_id}")
    async def demo_fail_next(
        tool_id: str,
        request: Request,
        payload: FailNextInput | None = None,
    ) -> dict[str, Any]:
        state = services(request)
        times = payload.times if payload else 1
        if not state.providers.force_failure(tool_id, times=times):
            raise HTTPException(status_code=404, detail="Tool not found")
        return {
            "status": "scheduled",
            "tool_id": tool_id,
            "times": times,
            "message": (
                "The next call will fail. Run the weather/currency demo task to see circuit-breaker substitution."
            ),
        }

    @application.post("/api/demo/drift/{tool_id}")
    async def demo_drift(
        tool_id: str, request: Request, background_tasks: BackgroundTasks
    ) -> dict[str, Any]:
        state = services(request)
        alert = state.auditor.inject_drift(
            tool_id, reason="Injected drift: response no longer matches the mapped schema."
        )
        if alert is None:
            raise HTTPException(status_code=404, detail="Tool not found")
        provider = state.graph.get(tool_id)
        if provider and state.settings.use_circuit_breaker:
            state.breakers.trip(
                state.breakers.link_key("client", provider.provider_id),
                f"drift alert {alert.alert_id}",
            )
        user, workspace_id, _ = session_context(request)
        hooks = state.platform.webhooks(str(user["user_id"]), workspace_id)
        if hooks:
            background_tasks.add_task(
                _deliver_webhooks,
                hooks,
                "drift.alert",
                {
                    "alert_id": alert.alert_id,
                    "tool_id": tool_id,
                    "provider_id": getattr(provider, "provider_id", ""),
                    "reason": "; ".join(getattr(alert, "reasons", []) or []),
                },
            )
        return {"status": "drift_injected", "alert": alert.model_dump(mode="json")}

    @application.post("/api/demo/trip/{tool_id}")
    async def demo_trip(tool_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        tool = state.graph.get(tool_id)
        if tool is None:
            raise HTTPException(status_code=404, detail="Tool not found")
        state.breakers.trip(
            state.breakers.link_key("client", tool.provider_id),
            "Manual trip from the monitoring panel.",
        )
        return {"status": "breaker_open", "tool_id": tool_id}

    @application.post("/api/demo/reset")
    async def demo_reset(request: Request) -> dict[str, Any]:
        services(request).reset_demo()
        return {"status": "reset", "message": "Trust, breakers, drift alerts and demo overrides cleared."}

    @application.get("/api/knowledge-collections")
    async def list_collections(request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view knowledge collections.")
        return {"collections": services(request).platform.collections(str(user["user_id"]), workspace_id)}

    @application.post("/api/knowledge-collections")
    async def create_collection(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to create a knowledge collection.")
        document_ids = payload.get("document_ids") if isinstance(payload.get("document_ids"), list) else []
        for document_id in document_ids:
            if not state.providers.document_store.can_access(str(document_id), str(user["user_id"]), workspace_id, authenticated):
                raise HTTPException(status_code=404, detail="Selected knowledge source not found")
        try:
            collection = state.platform.create_collection(
                str(user["user_id"]), workspace_id,
                str(payload.get("name") or ""), str(payload.get("description") or ""),
                [str(item) for item in document_ids],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        state.platform.audit(str(user["user_id"]), workspace_id, "collection.created", collection.get("collection_id", ""))
        return {"collection": collection}

    @application.patch("/api/knowledge-collections/{collection_id}")
    async def update_collection(collection_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to update a knowledge collection.")
        document_ids = None
        if "document_ids" in payload:
            document_ids = payload["document_ids"] if isinstance(payload["document_ids"], list) else []
            for document_id in document_ids:
                if not state.providers.document_store.can_access(str(document_id), str(user["user_id"]), workspace_id, authenticated):
                    raise HTTPException(status_code=404, detail="Selected knowledge source not found")
            document_ids = [str(item) for item in document_ids]
        try:
            collection = state.platform.update_collection(
                collection_id, str(user["user_id"]), workspace_id,
                name=str(payload["name"]) if "name" in payload else None,
                description=str(payload["description"]) if "description" in payload else None,
                document_ids=document_ids,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        if not collection:
            raise HTTPException(status_code=404, detail="Knowledge collection not found")
        state.platform.audit(str(user["user_id"]), workspace_id, "collection.updated", collection_id)
        return {"collection": collection}

    @application.delete("/api/knowledge-collections/{collection_id}")
    async def delete_collection(collection_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to delete a knowledge collection.")
        if not state.platform.delete_collection(collection_id, str(user["user_id"]), workspace_id):
            raise HTTPException(status_code=404, detail="Knowledge collection not found")
        state.platform.audit(str(user["user_id"]), workspace_id, "collection.deleted", collection_id)
        return {"deleted": True, "collection_id": collection_id}

    @application.post("/api/documents")
    async def upload_document(request: Request, file: UploadFile = File(...), agent_id: str = Form(""), scope: str = Form("workspace")) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in before uploading a private knowledge source.")
        clean_agent_id = str(agent_id or "").strip()
        clean_scope = scope if scope in {"workspace", "agent"} else "workspace"
        if clean_scope == "agent":
            if not clean_agent_id or not state.platform.agent(clean_agent_id, str(user["user_id"]), workspace_id):
                raise HTTPException(status_code=422, detail="Agent-scoped memory needs an agent in this workspace.")
        data = await file.read()
        if len(data) > 10 * 1024 * 1024:
            raise HTTPException(status_code=413, detail="Document exceeds the 10 MB limit")
        try:
            info = state.providers.document_store.add_document(
                file.filename or "uploaded.txt",
                data,
                owner_user_id=str(user["user_id"]),
                owner_workspace_id=workspace_id,
                agent_id=clean_agent_id,
                scope=clean_scope,
            )
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "document": info.model_dump(mode="json"),
            "documents": state.providers.document_store.list_accessible(str(user["user_id"]), workspace_id, True),
        }

    @application.get("/api/documents")
    async def list_documents(request: Request, agent_id: str = "") -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        store = services(request).providers.document_store
        return {"documents": store.list_accessible(str(user["user_id"]), workspace_id, authenticated, agent_id=agent_id or None)}

    @application.get("/api/documents/search")
    async def search_documents(
        request: Request, q: str = Query(..., min_length=1), top_k: int = Query(5, ge=1, le=50)
    ) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        store = services(request).providers.document_store
        accessible_ids = [
            item["document_id"] for item in store.list_accessible(str(user["user_id"]), workspace_id, authenticated)
        ]
        results = store.search_documents(q, top_k, document_ids=accessible_ids) if accessible_ids else []
        return {"query": q, "results": results}

    @application.get("/api/documents/{document_id}")
    async def get_document(document_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        store = services(request).providers.document_store
        document = store.get(document_id)
        if document is None or not store.can_access(document_id, str(user["user_id"]), workspace_id, authenticated):
            raise HTTPException(status_code=404, detail="Document not found")
        return {
            "document": {
                "document_id": document["document_id"],
                "name": document["name"],
                "size_bytes": document["size_bytes"],
                "text_chars": len(document["text"]),
                "tags": document.get("tags", []),
                "visibility": document.get("visibility", "private"),
                "can_edit": authenticated
                and document.get("owner_user_id") == str(user["user_id"])
                and document.get("owner_workspace_id") == workspace_id,
                "chunks": document.get("chunks", document.get("chunk_count", 0)),
                "created_at": document["created_at"],
                "text": document["text"],
            }
        }

    @application.delete("/api/documents/{document_id}")
    async def delete_document(document_id: str, request: Request) -> dict[str, Any]:
        store = services(request).providers.document_store
        require_document_owner(store, document_id, request)
        deleted = store.delete(document_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Document not found")
        return {"deleted": True, "document_id": document_id}

    @application.put("/api/documents/{document_id}/tags")
    async def set_document_tags(document_id: str, payload: DocumentTagsInput, request: Request) -> dict[str, Any]:
        store = services(request).providers.document_store
        require_document_owner(store, document_id, request)
        if not store.set_tags(document_id, payload.tags):
            raise HTTPException(status_code=404, detail="Document not found")
        document = store.get(document_id)
        return {"document": document}

    @application.get("/api/documents/{document_id}/chunks")
    async def get_document_chunks(document_id: str, request: Request) -> dict[str, Any]:
        store = services(request).providers.document_store
        user, workspace_id, authenticated = session_context(request)
        if not store.can_access(document_id, str(user["user_id"]), workspace_id, authenticated):
            raise HTTPException(status_code=404, detail="Document not found")
        return {"chunks": store.get_chunks(document_id)}

    @application.put("/api/documents/{document_id}/visibility")
    async def set_document_visibility(document_id: str, payload: dict[str, str], request: Request) -> dict[str, Any]:
        state = services(request)
        store = services(request).providers.document_store
        require_document_owner(store, document_id, request)
        user, workspace_id, _ = session_context(request)
        visibility = str(payload.get("visibility", "private"))
        if visibility == "public":
            if state.platform.member_role(str(user["user_id"]), workspace_id) != "admin":
                raise HTTPException(status_code=403, detail="Only workspace admins can publish a public source.")
        if not store.set_visibility(document_id, str(user["user_id"]), workspace_id, visibility):
            raise HTTPException(status_code=404, detail="Knowledge source not found")
        document = store.get(document_id) or {}
        document.pop("owner_user_id", None)
        document.pop("owner_workspace_id", None)
        return {"document": document}

    # -- code workspaces (permission-controlled file edits and pytest) -----
    def _code_manager(request: Request):
        from app.providers.code_workspace import CodeWorkspaceManager

        return CodeWorkspaceManager(services(request).settings)

    @application.get("/api/code/workspaces")
    async def list_code_workspaces(request: Request) -> dict[str, Any]:
        manager = _code_manager(request)
        return {
            "workspaces": [
                {"name": name, "files": manager.list_files(name)}
                for name in manager.list_workspaces()
            ]
        }

    @application.post("/api/code/workspaces")
    async def create_code_workspace(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        from app.providers.code_workspace import WorkspaceError

        _, _, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in before creating a code workspace.")
        manager = _code_manager(request)
        try:
            workspace = manager.create_workspace(
                str(payload.get("name") or ""), payload.get("files") or {}
            )
        except WorkspaceError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return workspace

    @application.get("/api/code/workspaces/{name}")
    async def get_code_workspace(name: str, request: Request) -> dict[str, Any]:
        from app.providers.code_workspace import WorkspaceError

        manager = _code_manager(request)
        try:
            return {"workspace": name, "files": manager.list_files(name)}
        except WorkspaceError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @application.get("/api/code/workspaces/{name}/files/{path:path}")
    async def read_code_file(name: str, path: str, request: Request) -> dict[str, Any]:
        from app.providers.code_workspace import WorkspaceError

        manager = _code_manager(request)
        try:
            return {"workspace": name, "path": path, "content": manager.read_file(name, path)}
        except WorkspaceError as exc:
            message = str(exc)
            status_code = 404 if "not exist" in message or "not found" in message else 422
            raise HTTPException(status_code=status_code, detail=message) from exc

    @application.put("/api/code/workspaces/{name}/files/{path:path}")
    async def write_code_file(
        name: str, path: str, payload: dict[str, Any], request: Request
    ) -> dict[str, Any]:
        from app.providers.code_workspace import WorkspaceError

        _, _, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in before editing a code workspace.")
        manager = _code_manager(request)
        try:
            manager.write_file(name, path, str(payload.get("content") or ""))
        except WorkspaceError as exc:
            status_code = 404 if "not exist" in str(exc) else 422
            raise HTTPException(status_code=status_code, detail=str(exc)) from exc
        return {"workspace": name, "path": path, "saved": True}

    @application.post("/api/code/workspaces/{name}/run")
    async def run_code_workspace_tests(name: str, request: Request) -> dict[str, Any]:
        from app.providers.code_workspace import WorkspaceError

        _, _, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in before running workspace tests.")
        manager = _code_manager(request)
        try:
            result = manager.run_tests(name)
        except WorkspaceError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        result.pop("tests", None)
        return {"workspace": name, "test_results": result}

    @application.post("/api/corrections")
    async def submit_correction(payload: CorrectionRequest, request: Request) -> dict[str, Any]:
        state = services(request)
        correction = state.mapper.submit_correction(payload, correlation_id=new_id("req"))
        return correction.model_dump(mode="json")

    @application.post("/api/listings")
    async def submit_listing(payload: ListingIngestRequest, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in and use the review queue to submit an API listing.")
        require_admin(user, workspace_id, state)
        mapped = state.mapper.submit_listing(payload, correlation_id=new_id("req"))
        return mapped.model_dump(mode="json")

    @application.get("/api/staged")
    async def staged(request: Request) -> dict[str, Any]:
        return services(request).mapper.staged()

    @application.post("/api/baselines/{name}")
    async def run_baseline(
        name: str,
        payload: TaskInput,
        request: Request,
    ) -> dict[str, Any]:
        state = services(request)
        if name == "b1":
            result = await state.b1.run(payload.task)
        elif name == "b2":
            result = await state.b2.run(payload.task)
        else:
            raise HTTPException(status_code=404, detail="Baseline must be b1 or b2")
        return {
            "baseline": result.baseline,
            "task": result.task,
            "status": result.status,
            "answer": result.answer,
            "rankings": result.rankings,
            "error": result.error,
            "duration_ms": result.duration_ms,
        }

    # Offline benchmark suites are expensive (~1 min), so a run executes as a
    # background task and the UI polls this state until it finishes.
    _EVAL_RUN: dict[str, Any] = {
        "running": False,
        "error": None,
        "started_at": None,
        "finished_at": None,
    }

    @application.get("/api/evaluations")
    async def evaluations(request: Request) -> dict[str, Any]:
        reports_dir = BASE_DIR / "reports"
        reports = []
        for path in sorted(reports_dir.glob("*.json")):
            try:
                payload = json.loads(path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                continue
            reports.append({"name": path.stem, "summary": payload})
        history: list[dict[str, Any]] = []
        try:
            _user, _ws, _auth = session_context(request)
            if _auth:
                history = services(request).platform.evaluation_history(_ws, limit=20)
        except Exception:  # noqa: BLE001 - public report listing must not break
            history = []
        return {"reports": reports, "run": dict(_EVAL_RUN), "history": history}

    @application.post("/api/evaluations/run")
    async def run_evaluations(
        request: Request, background_tasks: BackgroundTasks
    ) -> dict[str, Any]:
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(
                status_code=401, detail="Sign in to run evaluation suites."
            )
        if _EVAL_RUN["running"]:
            return {"status": "running", "already": True, "run": dict(_EVAL_RUN)}
        _EVAL_RUN.update(
            running=True,
            error=None,
            started_at=datetime.now(UTC).isoformat(),
            finished_at=None,
        )

        async def _evaluate() -> None:
            from app.evaluation.run_all import evaluate_all

            try:
                # evaluate_all() drives its own event loop; run it on a worker
                # thread so the request loop stays responsive for ~60s.
                await asyncio.to_thread(lambda: asyncio.run(evaluate_all()))
                # Persist one history row per suite report (workspace-scoped).
                try:
                    _platform = services(request).platform
                    for _path in sorted((BASE_DIR / "reports").glob("*.json")):
                        try:
                            _payload = json.loads(_path.read_text(encoding="utf-8"))
                        except (OSError, json.JSONDecodeError):
                            continue
                        _metrics = _payload.get("metrics") if isinstance(_payload, dict) else None
                        _platform.record_evaluation_run(
                            _path.stem, str(user["user_id"]), workspace_id,
                            _metrics if isinstance(_metrics, dict) else {},
                            mode="suite", status="completed",
                        )
                except Exception:  # noqa: BLE001 - history is best-effort, never fail the run
                    pass
                _EVAL_RUN.update(
                    running=False,
                    error=None,
                    finished_at=datetime.now(UTC).isoformat(),
                )
            except Exception as exc:  # noqa: BLE001 - surfaced honestly to the UI
                _EVAL_RUN.update(
                    running=False,
                    error=str(exc),
                    finished_at=datetime.now(UTC).isoformat(),
                )

        background_tasks.add_task(_evaluate)
        return {"status": "running", "already": False, "run": dict(_EVAL_RUN)}

    # Capability-contract probes for per-agent-version evaluation. Only tools
    # that actually exist in the registry are probed; unmapped capabilities
    # are reported as skipped, never scored as passed.
    _EVAL_PROBES: dict[str, str] = {
        "github-search": "Search GitHub repositories for langgraph",
        "arxiv-search": "Search arXiv papers about retrieval augmented generation",
        "stackexchange-search": "Search Stack Exchange questions about Python decorators",
        "coingecko-price": "What is the current price of Bitcoin in USD?",
        "frankfurter-currency": "What is the exchange rate from USD to EUR?",
        "yahoo-finance-quote": "What is the current stock price of Apple?",
        "open-meteo-forecast": "What is the weather forecast for Berlin?",
        "restcountries-facts": "Tell me facts about France",
        "worldbank-indicator": "What is the GDP of Germany?",
    }

    @application.post("/api/evaluations/agent")
    async def evaluate_agent_version(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        """Run capability probes through the runtime for one agent version.

        Scores the version's actual tool contract (its capabilities) â€” the
        same execution path as a real task run. Results persist as an
        evaluation_runs row so versions can be compared on real outcomes.
        """
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to evaluate an agent version.")
        agent_id = str(payload.get("agent_id") or "")
        versions = state.platform.agent_versions(agent_id, str(user["user_id"]), workspace_id)
        if versions is None:
            raise HTTPException(status_code=404, detail="Agent not found.")
        version_id = str(payload.get("version_id") or "")
        chosen = next((v for v in versions if v["version_id"] == version_id), None)
        if chosen is None:
            chosen = next((v for v in versions if v["status"] == "published"), None) or (versions[0] if versions else None)
        if chosen is None:
            raise HTTPException(status_code=404, detail="No version available to evaluate.")
        caps = [str(c) for c in chosen.get("capabilities") or []]
        probes = [(cap, task) for cap, task in _EVAL_PROBES.items() if cap in caps]
        skipped_caps = [c for c in caps if c not in _EVAL_PROBES]
        if not probes:
            raise HTTPException(
                status_code=422,
                detail="This version's capabilities have no live probes yet (document-qa needs documents; others are unmapped).",
            )
        results: list[dict[str, Any]] = []
        _token = set_current_workspace(workspace_id)
        try:
            for cap, task in probes:
                outcome = await state.client.run(task, allowed_tool_ids=caps)
                state.traces.set_owner(outcome.task_id, str(user["user_id"]), workspace_id)
                passed = outcome.status.value == "completed" and bool((outcome.answer or "").strip())
                results.append({
                    "capability": cap, "task": task, "status": outcome.status.value,
                    "passed": passed, "task_id": outcome.task_id,
                    "tokens": int(outcome.metrics.tokens or 0),
                    "answer_excerpt": (outcome.answer or "")[:300],
                })
        finally:
            reset_current_workspace(_token)
        passed_count = sum(1 for r in results if r["passed"])
        metrics = {
            "tested": len(results), "passed": passed_count,
            "pass_rate": round(passed_count / len(results), 4) if results else 0.0,
            "tokens_total": sum(int(r["tokens"]) for r in results),
            "skipped_capabilities": skipped_caps,
        }
        record = state.platform.record_evaluation_run(
            "agent-version", str(user["user_id"]), workspace_id, metrics,
            mode="agent", agent_id=agent_id, version_id=chosen["version_id"],
            detail={"version": chosen["version"], "capabilities": caps, "probes": results},
        )
        return {**record, "metrics": metrics, "detail": {"version": chosen["version"], "capabilities": caps, "probes": results}}

    @application.get("/api/evaluations/history")
    async def evaluation_history(request: Request, agent_id: str = "", version_id: str = "") -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view evaluation history.")
        rows = state.platform.evaluation_history(workspace_id, agent_id=agent_id, version_id=version_id)
        return {"history": rows, "count": len(rows)}

    @application.get("/api/evaluations/compare")
    async def evaluation_compare(request: Request, agent_id: str = "", a: str = "", b: str = "") -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to compare evaluations.")
        rows = state.platform.evaluation_history(workspace_id, agent_id=agent_id)
        # Accept either a run_id or a version_id for each side. Run ids let
        # users compare two runs of the same version (e.g. after a retry).
        latest_a = next((r for r in rows if r["run_id"] == a), None) or next((r for r in rows if r["version_id"] == a), None)
        latest_b = next((r for r in rows if r["run_id"] == b), None) or next((r for r in rows if r["version_id"] == b), None)
        if not latest_a or not latest_b:
            raise HTTPException(status_code=404, detail="Both evaluations need a run first.")
        rate_a = float((latest_a.get("metrics") or {}).get("pass_rate") or 0)
        rate_b = float((latest_b.get("metrics") or {}).get("pass_rate") or 0)
        return {
            "a": {"run_id": latest_a["run_id"], "version_id": latest_a["version_id"], "metrics": latest_a["metrics"], "created_at": latest_a["created_at"]},
            "b": {"run_id": latest_b["run_id"], "version_id": latest_b["version_id"], "metrics": latest_b["metrics"], "created_at": latest_b["created_at"]},
            "delta_pass_rate": round(rate_b - rate_a, 4),
        }

    @application.get("/api/reasoning/strategies")
    async def reasoning_strategies(request: Request) -> dict[str, Any]:
        state = services(request)
        current = getattr(state.settings, "reasoning_pattern", "react")
        return {
            "current": current,
            "default": current,
            "mode": getattr(state.settings, "reasoning_mode", "hybrid"),
            "strategies": [
                {"id":"zero_shot","name":"Zero-shot","description":"Direct answer/plan with no examples. Fast baseline.","when_to_use":"Simple, well-understood tasks."},
                {"id":"one_shot","name":"One-shot","description":"Uses one example to anchor format and decomposition.","when_to_use":"When you want light guidance with low token cost."},
                {"id":"few_shot","name":"Few-shot","description":"Uses small in-prompt examples to guide format and decomposition.","when_to_use":"When consistent structured output is needed."},
                {"id":"react","name":"ReAct","description":"Reason + Act style: think, choose tool/action, observe results, continue.","when_to_use":"Tool-using tasks needing stepwise decisions."},
                {"id":"cot","name":"Chain of Thought","description":"Concise step-by-step reasoning before the final plan/answer.","when_to_use":"Multi-step reasoning where explanation helps quality."},
                {"id":"tot","name":"Tree of Thought","description":"Considers multiple candidate decompositions/branches, then selects the best.","when_to_use":"Ambiguous tasks with several plausible plans."},
            ],
            "notes": [
                "Strategies are configurable per request via task.reasoning_pattern or globally via AB_REASONING_PATTERN.",
                "Decision traces expose selected strategy, planner thought/alternatives, and reflection verdict without exposing hidden system prompts."
            ],
        }

    @application.get("/api/reasoning/decisions")
    async def reasoning_decisions(request: Request, limit: int = 20) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        limit = max(1, min(limit, 100))
        rows = state.traces.list_recent(limit=limit, owner_user_id=str(user["user_id"]), workspace_id=workspace_id)
        items = []
        for row in rows:
            task_id = row.get("task_id")
            result = state.traces.get_result(task_id, owner_user_id=str(user["user_id"]), workspace_id=workspace_id) if task_id else None
            if result is None:
                continue
            trace = result.trace or []
            strategy_event = next((e for e in reversed(trace) if e.event_type == "reasoning_strategy"), None)
            reflection_event = next((e for e in reversed(trace) if e.event_type == "self_reflection"), None)
            items.append({
                "task_id": result.task_id,
                "task": result.task,
                "status": result.status,
                "created_at": result.created_at.isoformat() if result.created_at else None,
                "reasoning_pattern": result.reasoning_pattern or result.metrics.reasoning_pattern,
                "reasoning_mode": result.reasoning_mode,
                "reasoning_trace": result.reasoning_trace,
                "strategy_event": strategy_event.data if strategy_event else None,
                "reflection": reflection_event.data if reflection_event else None,
                "final_outcome": {"status": result.status, "answer_preview": (result.answer or "")[:280], "warnings": (result.warnings or [])[:5]},
                "metrics": result.metrics.model_dump(mode="json"),
            })
        return {"decisions": items, "count": len(items)}

    @application.get("/api/tasks/{task_id}/insights")
    async def task_insights(task_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        result = state.traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Task not found")
        payload = result.model_dump(mode="json")
        payload["trace"] = [event.model_dump(mode="json") for event in state.traces.events(task_id)]
        return {"task_id": task_id, "task": result.task, **build_task_insights(payload)}

    @application.post("/api/tasks/{task_id}/retry")
    async def retry_task_repaired(task_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        original = state.traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if original is None:
            raise HTTPException(status_code=404, detail="Task not found")
        repaired_task, changes, next_mode = repair_request(str(original.task), original.model_dump(mode="json"))
        _token = set_current_workspace(workspace_id)
        try:
            result = await state.client.run(repaired_task, reasoning_mode=next_mode)
        finally:
            reset_current_workspace(_token)
        state.traces.set_owner(result.task_id, str(user["user_id"]), workspace_id)
        state.platform.audit(
            str(user["user_id"]), workspace_id, "task.repaired_retry", f"{task_id}->{result.task_id}"
        )
        return {
            "original_task_id": task_id,
            "repair": {"changes": changes, "reasoning_mode": next_mode, "task": repaired_task},
            "result": result,
        }

    @application.post("/api/compare")
    async def compare_task_modes(payload: TaskCompareInput, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, _ = session_context(request)
        modes = list(dict.fromkeys(payload.modes))[:2]
        if not modes:
            modes = ["hybrid", "none"]
        elif len(modes) == 1:
            modes.append("none" if modes[0] != "none" else "hybrid")
        rows: list[dict[str, Any]] = []
        for mode in modes[:2]:
            _token = set_current_workspace(workspace_id)
            try:
                result = await state.client.run(payload.task, reasoning_mode=mode)
            finally:
                reset_current_workspace(_token)
            state.traces.set_owner(result.task_id, str(user["user_id"]), workspace_id)
            data = result.model_dump(mode="json")
            insights = build_task_insights(data)
            rows.append(
                {
                    "task_id": result.task_id,
                    "reasoning_mode": mode,
                    "status": str(getattr(result.status, "value", result.status)),
                    "answer": result.answer,
                    "duration_ms": round(float(result.duration_ms or 0), 1),
                    "confidence": insights["confidence"],
                    "steps": insights["steps"],
                    "sources": insights["sources"],
                    "mode": result.mode,
                }
            )
        state.platform.audit(
            str(user["user_id"]), workspace_id, "task.compared", ",".join(r["task_id"] for r in rows)
        )
        return {"task": payload.task, "runs": rows, "difference": compare_runs(rows)}

    @application.post("/api/tasks/{task_id}/save-as-workflow")
    async def save_execution_as_workflow(task_id: str, request: Request) -> dict[str, Any]:
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to save an execution as a workflow.")
        result = state.traces.get_result(task_id, str(user["user_id"]), workspace_id)
        if result is None:
            raise HTTPException(status_code=404, detail="Task not found")
        name, graph = workflow_graph_from_result(result.model_dump(mode="json"))
        if graph is None:
            raise HTTPException(
                status_code=422,
                detail="This execution has no completed tool steps to save as a workflow.",
            )
        ordered, errors = validate_workflow_graph(graph, state.platform, workspace_id, str(user["user_id"]), state.graph)
        if errors:
            raise HTTPException(
                status_code=422,
                detail={"message": "Workflow needs changes before it can be saved.", "errors": errors},
            )
        graph_payload: dict[str, Any] = {"nodes": ordered, "metadata": {"created_from_task": task_id}}
        try:
            workflow = state.platform.create_workflow_graph(str(user["user_id"]), workspace_id, name, graph_payload)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        state.platform.audit(
            str(user["user_id"]), workspace_id, "workflow.saved_from_execution", f"{task_id}:{workflow['workflow_id']}"
        )
        return {"workflow": workflow, "source_task_id": task_id}

    async def _run_task_in_background(
        state: AppServices,
        task_id: str,
        user_id: str,
        workspace_id: str,
        task: str,
        document_ids: list[str],
        reasoning_mode: str | None,
        follow_up_result: TaskResult | None,
    ) -> None:
        token = set_current_workspace(workspace_id)
        try:
            result = await state.client.run(
                task,
                task_id=task_id,
                document_ids=document_ids,
                reasoning_mode=reasoning_mode,
                follow_up_result=follow_up_result,
            )
        except Exception as exc:  # noqa: BLE001 - report the failure as a stored result
            result = TaskResult(
                task_id=task_id,
                task=task,
                status="failed",
                error=str(exc),
                answer=f"I could not complete the task: {exc}",
            )
            state.traces.save_result(result)
        finally:
            reset_current_workspace(token)
        state.traces.set_owner(result.task_id, user_id, workspace_id)
        events = getattr(state, "events", None)
        if events is not None:
            events.publish(
                workspace_id,
                "task_completed" if result.status == "completed" else "task_failed",
                kind="TaskOutcome",
                task_id=result.task_id,
                status=result.status,
                duration_ms=result.duration_ms,
            )
        state.platform.audit(user_id, workspace_id, "task.completed", result.task_id)
        live = getattr(application.state, "live_tasks", None)
        if live is not None:
            live.pop(task_id, None)

    @application.post("/api/tasks/start", status_code=202)
    async def start_task_async(payload: TaskInput, request: Request) -> dict[str, Any]:
        """Start a task in the background so the UI can follow live trace steps."""
        state = services(request)
        user, workspace_id, authenticated = session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to start a task with live progress.")
        document_ids = list(
            dict.fromkeys([*payload.document_ids, *([payload.document_id] if payload.document_id else [])])
        )
        if len(document_ids) > 20:
            raise HTTPException(status_code=422, detail="A task can use at most 20 knowledge sources")
        missing_documents = [
            document_id
            for document_id in document_ids
            if not state.providers.document_store.can_access(
                document_id, str(user["user_id"]), workspace_id, authenticated
            )
        ]
        if missing_documents:
            raise HTTPException(
                status_code=404, detail={"message": "Knowledge source not found", "ids": missing_documents}
            )
        follow_up_result = None
        if payload.follow_up_task_id:
            follow_up_result = state.traces.get_result(
                payload.follow_up_task_id, str(user["user_id"]), workspace_id
            )
            if follow_up_result is None:
                raise HTTPException(
                    status_code=404, detail={"message": "Previous execution not found in this workspace"}
                )
        task_id = new_id("task")
        live = getattr(application.state, "live_tasks", None)
        if live is None:
            live = {}
            application.state.live_tasks = live
        live[task_id] = {"user_id": str(user["user_id"]), "workspace_id": workspace_id, "task": payload.task}
        asyncio.create_task(
            _run_task_in_background(
                state,
                task_id,
                str(user["user_id"]),
                workspace_id,
                payload.task,
                document_ids,
                payload.reasoning_mode,
                follow_up_result,
            )
        )
        return {"task_id": task_id, "status": "running"}

    @application.get("/api/tasks/{task_id}/progress")
    async def task_progress(task_id: str, request: Request) -> dict[str, Any]:
        """Live trace steps for an in-flight or finished task owned by this workspace."""
        state = services(request)
        user, workspace_id, _ = session_context(request)
        user_id = str(user["user_id"])
        result = state.traces.get_result(task_id, user_id, workspace_id)
        live = getattr(request.app.state, "live_tasks", {}) or {}
        meta = live.get(task_id)
        owned_live = bool(meta and meta.get("user_id") == user_id and meta.get("workspace_id") == workspace_id)
        if result is None and not owned_live:
            raise HTTPException(status_code=404, detail="Task not found")
        try:
            events = state.traces.events(task_id)
        except Exception:  # noqa: BLE001 - progress is best-effort
            events = []
        return {
            "task_id": task_id,
            "done": result is not None and not owned_live,
            "status": str(getattr(result.status, "value", result.status)) if result is not None else "running",
            "events": [
                {
                    "event_type": event.event_type,
                    "actor": event.actor,
                    "summary": event.summary,
                    "timestamp": event.timestamp.isoformat() if hasattr(event.timestamp, "isoformat") else str(event.timestamp),
                }
                for event in events[-30:]
            ],
        }

    return application


app = create_app()
