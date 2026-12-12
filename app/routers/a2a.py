"""Phase 9 â€” HTTP + JSON-RPC A2A transport (no app.schemas changes).

Adds:
  * ``GET /.well-known/agent-card.json`` â€” Agent Card (no admin endpoints).
  * ``POST /a2a`` â€” JSON-RPC 2.0 dispatch: ``message/send``, ``tasks/get``,
    ``agent/get``, ``agents/list``. Unknown methods -> JSON-RPC error. No fake
    success; agent errors -> JSON-RPC error.
  * read-only REST listing ``GET /a2a/agents``.

Uses the in-process `Broker` (Phase 8); reuses `services.agents` AgentRegistry
when available. No KG writes. No NVIDIA admin exposure.
"""

from __future__ import annotations

from typing import Any
from uuid import uuid4

from fastapi import FastAPI, Request
from starlette.concurrency import run_in_threadpool

from app.a2a import A2ATask, Broker
from app.a2a.broker import Broker as _Broker
from app.agents.agent_registry import AgentRegistry

PROTOCOL_VERSION = "1.0"


def _broker(request: Request) -> Broker:
    app: FastAPI = request.app
    cached = getattr(app.state, "a2a_broker", None)
    if cached is not None:
        return cached
    services = getattr(app.state, "services", None)
    registry = getattr(services, "agents", None) if services is not None else None
    if not isinstance(registry, AgentRegistry):
        registry = None
    broker = _Broker(registry)
    app.state.a2a_broker = broker
    return broker


def _agent_card(app: FastAPI) -> dict[str, Any]:
    return {
        "name": "AgentBazaar",
        "description": "Ontology-driven evidence-based multi-agent marketplace (NVIDIA-governed ontology).",
        "url": "/a2a",
        "version": getattr(app, "version", "0.0.0"),
        "protocolVersion": PROTOCOL_VERSION,
        "capabilities": {"streaming": False, "pushNotifications": False},
        "skills": [],
        "defaultInputModes": ["application/json"],
        "defaultOutputModes": ["application/json"],
    }


def register_a2a_routes(app: FastAPI) -> None:
    @app.get("/.well-known/agent-card.json")
    async def agent_card(request: Request) -> dict[str, Any]:
        return _agent_card(request.app)

    @app.get("/a2a/agents")
    async def list_agents(request: Request) -> dict[str, Any]:
        return {"agents": _broker(request).agents()}

    @app.post("/a2a")
    async def jsonrpc(request: Request) -> dict[str, Any]:
        try:
            body = await request.json()
        except Exception:  # noqa: BLE001
            return _err(None, -32700, "Parse error")
        if not isinstance(body, dict):
            return _err(None, -32600, "Invalid Request")
        rpc_id = body.get("id")
        method = body.get("method")
        params = body.get("params") or {}
        if body.get("jsonrpc") != "2.0" or not method:
            return _err(rpc_id, -32600, "Invalid Request")

        broker = _broker(request)
        try:
            if method in ("message/send", "tasks/send"):
                task = _params_to_task(params)
                # Broker.route runs the target agent's handler synchronously;
                # dispatch it off the event loop so a slow agent cannot block
                # every other request on this worker.
                result = (await run_in_threadpool(broker.route, task)).model_dump(mode="json")
                return _ok(rpc_id, result)
            if method == "tasks/get":
                tid = params.get("id") or params.get("task_id")
                history = [m.model_dump(mode="json") for m in broker.history(tid)]
                return _ok(rpc_id, {"id": tid, "history": history})
            if method in ("agent/get", "agentCard"):
                return _ok(rpc_id, _agent_card(request.app))
            if method in ("agents/list", "agent/list"):
                return _ok(rpc_id, {"agents": broker.agents()})
            return _err(rpc_id, -32601, f"Method not found: {method}")
        except Exception as exc:  # noqa: BLE001 - JSON-RPC error, not fake success
            return _err(rpc_id, -32603, f"Internal error: {exc}")


def _params_to_task(params: dict[str, Any]) -> A2ATask:
    message = params.get("message") or params
    payload = params.get("payload") or message.get("payload") or message.get("parts") or {}
    return A2ATask(
        id=str(params.get("id") or message.get("id") or uuid4().hex),
        capability=str(params.get("capability") or message.get("capability") or params.get("skill") or "default"),
        payload=payload if isinstance(payload, dict) else {"parts": payload},
        sender=str(params.get("sender") or message.get("sender") or "client"),
        recipient=params.get("recipient") or message.get("recipient") or params.get("agent"),
    )


def _ok(rpc_id: Any, result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rpc_id, "result": result}


def _err(rpc_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": rpc_id, "error": {"code": code, "message": message}}


