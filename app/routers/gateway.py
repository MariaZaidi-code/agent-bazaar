"""Gateway routes: worker WebSocket, delegation REST, messaging, memory, SSE.

Registered from the app lifespan alongside the A2A and ontology-governance
routers. Session-authenticated browser calls and token-authenticated worker
calls share the same store; the hub fans real events out to SSE subscribers
for the frontend live views.
"""

from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse, StreamingResponse

from app.gateway import protocol as proto
from app.gateway.store import Connection, GatewayHub, GatewayStore
from app.platform import SESSION_COOKIE, WORKSPACE_COOKIE

HEARTBEAT_S = proto.HEARTBEAT_INTERVAL_MS / 1000.0


def _session_context(request: Request) -> tuple[dict[str, Any], str, bool]:
    services = request.app.state.services
    token = request.cookies.get(SESSION_COOKIE)
    user = services.platform.session_user(token)
    authenticated = user is not None
    if user is None:
        user = {"user_id": "guest", "email": "", "display_name": "Guest", "is_admin": False}
    workspace_id = request.cookies.get(WORKSPACE_COOKIE) or (
        services.platform.preferred_workspace(str(user["user_id"])) if authenticated else "ws_demo"
    )
    return user, workspace_id, authenticated


def _agent_caller(request: Request, store: GatewayStore) -> dict[str, Any] | None:
    auth = request.headers.get("authorization") or ""
    token = ""
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
    if not token:
        token = request.headers.get("x-api-key") or ""
    return store.agent_by_token(token) if token else None


def _audit(request: Request, user_id: str, workspace_id: str, action: str, detail: str = "") -> None:
    try:
        request.app.state.services.platform.audit(user_id, workspace_id, action, detail)
    except Exception:
        pass


def register_gateway_routes(application: FastAPI, store: GatewayStore, hub: GatewayHub) -> None:
    @application.post("/api/gateway/agents/register")
    async def register_agent(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = _session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to register a gateway agent.")
        name = str(payload.get("name") or "").strip()
        if not name:
            raise HTTPException(status_code=422, detail="name is required.")
        capabilities = payload.get("capabilities") or []
        if isinstance(capabilities, str):
            capabilities = [c.strip() for c in capabilities.split(",") if c.strip()]
        endpoint = str(payload.get("endpoint") or "").strip()
        delivery = str(payload.get("delivery_mode") or ("push" if endpoint else "ws"))
        if delivery not in ("ws", "push"):
            raise HTTPException(status_code=422, detail="delivery_mode must be 'ws' or 'push'.")
        if delivery == "push" and not endpoint:
            raise HTTPException(status_code=422, detail="endpoint is required for push delivery.")
        agent, token = store.register_agent(
            workspace_id=workspace_id,
            owner_user_id=str(user["user_id"]),
            name=name,
            description=str(payload.get("description") or ""),
            capabilities=[str(c) for c in capabilities if isinstance(c, str)],
            capacity=int(payload.get("capacity") or 5),
            price_hint=payload.get("price_hint"),
            endpoint=endpoint,
            delivery_mode=delivery,
        )
        _audit(request, str(user["user_id"]), workspace_id, "gateway.agent_registered", agent["agent_id"])
        return {
            "agent": agent,
            "token": token,
            "websocket": {"url": f"/ws?token={token}&v=1", "protocol_version": proto.GATEWAY_PROTOCOL_VERSION},
        }

    @application.get("/api/gateway/agents")
    async def list_agents(request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = _session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view gateway agents.")
        agents = []
        for agent in store.list_agents(workspace_id):
            conn = hub.connection_for(agent["agent_id"])
            agent = {
                **agent,
                "connected": conn is not None and agent["status"] == "active",
                "capacity_used": conn.capacity_used if conn else 0,
                "capacity_max": conn.capacity_max if conn else agent.get("capacity") or 5,
                "session_id": conn.session_id if conn else None,
            }
            agents.append(agent)
        return {"agents": agents}

    @application.delete("/api/gateway/agents/{agent_id}")
    async def delete_agent(agent_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = _session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to manage gateway agents.")
        if not store.deactivate_agent(agent_id, workspace_id):
            raise HTTPException(status_code=404, detail="Gateway agent not found.")
        conn = hub.connection_for(agent_id)
        if conn is not None:
            try:
                await conn.ws.close(code=4011)
            except Exception:
                pass
        _audit(request, str(user["user_id"]), workspace_id, "gateway.agent_deactivated", agent_id)
        return {"ok": True}

    @application.post("/api/gateway/call")
    async def gateway_call(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        caller_agent = _agent_caller(request, store)
        user, workspace_id, authenticated = _session_context(request)
        if caller_agent is not None:
            workspace_id = caller_agent["workspace_id"]
            caller_user = caller_agent["owner_user_id"]
        elif authenticated:
            caller_user = str(user["user_id"])
        else:
            raise HTTPException(status_code=401, detail="Sign in or provide a gateway agent token to delegate a task.")
        task = str(payload.get("task") or "").strip()
        if len(task) < 3:
            raise HTTPException(status_code=422, detail="task is required (min 3 chars).")
        timeout_ms = int(payload.get("timeout_ms") or 60_000)
        timeout_ms = max(1_000, min(timeout_ms, 300_000))
        timeout_s = timeout_ms / 1000.0

        agents = store.list_agents(workspace_id)
        active = [a for a in agents if a["status"] == "active"]
        target: dict[str, Any] | None = None
        agent_id = str(payload.get("agent_id") or "")
        capability = str(payload.get("capability") or "")
        if agent_id:
            target = next((a for a in active if a["agent_id"] == agent_id), None)
            if target is None:
                raise HTTPException(status_code=404, detail="Gateway agent not found in this workspace.")
        elif capability:
            connected = [
                a for a in active if capability in (a.get("capabilities") or []) and hub.is_connected(a["agent_id"])
            ]
            any_match = [a for a in active if capability in (a.get("capabilities") or [])]
            target = (connected or any_match or [None])[0]
            if target is None:
                raise HTTPException(status_code=404, detail=f"No gateway agent offers capability {capability!r}.")
        else:
            raise HTTPException(status_code=422, detail="agent_id or capability is required.")

        job = store.create_job(
            workspace_id=workspace_id,
            agent_id=target["agent_id"],
            task=task,
            payload=payload.get("payload") if isinstance(payload.get("payload"), dict) else {},
            caller_agent_id=caller_agent["agent_id"] if caller_agent else None,
            parent_job_id=str(payload.get("parent_job_id") or "") or None,
        )
        hub.publish({"type": "job_dispatched", "job_id": job["job_id"], "agent_id": target["agent_id"], "task": task})
        _audit(request, caller_user, workspace_id, "gateway.job_dispatched", job["job_id"])

        conn = hub.connection_for(target["agent_id"])
        if conn is not None:
            if conn.capacity_used >= conn.capacity_max:
                store.update_job(job["job_id"], status="failed", error="agent at capacity", finished=True)
                hub.publish(
                    {
                        "type": "job_failed",
                        "job_id": job["job_id"],
                        "agent_id": target["agent_id"],
                        "error": "agent at capacity",
                    }
                )
                raise HTTPException(status_code=409, detail="Target gateway agent is at capacity.")
            fut = hub.new_job_future(job["job_id"])
            deadline_ts = int((time.time() + timeout_s) * 1000)
            store.update_job(job["job_id"], status="dispatched", dispatched=True)
            conn.capacity_used += 1
            try:
                await conn.ws.send_json(
                    proto.envelope(
                        proto.OP_JOB_DISPATCH,
                        {
                            "job_id": job["job_id"],
                            "task": task,
                            "payload": job.get("payload") or {},
                            "timeout_ms": timeout_ms,
                            "deadline_ts": deadline_ts,
                            "session_id": job["job_id"],
                            "context": {
                                "caller_agent_id": caller_agent["agent_id"] if caller_agent else None,
                                "parent_job_id": payload.get("parent_job_id"),
                                "streaming": True,
                            },
                        },
                        conn.next_seq(),
                    )
                )
            except Exception:
                conn.capacity_used = max(0, conn.capacity_used - 1)
                hub.drop_job(job["job_id"])
                store.update_job(
                    job["job_id"], status="failed", error="agent connection lost during dispatch", finished=True
                )
                raise HTTPException(status_code=502, detail="Agent connection lost during dispatch.") from None
            try:
                outcome = await asyncio.wait_for(fut, timeout=timeout_s)
            except TimeoutError:
                hub.drop_job(job["job_id"])
                conn.capacity_used = max(0, conn.capacity_used - 1)
                store.update_job(
                    job["job_id"], status="timeout", error=f"no response within {timeout_ms}ms", finished=True
                )
                hub.publish({"type": "job_timeout", "job_id": job["job_id"], "agent_id": target["agent_id"]})
                try:
                    await conn.ws.send_json(
                        proto.envelope(
                            proto.OP_JOB_CANCELLED,
                            {"job_id": job["job_id"], "reason": "timeout"},
                            conn.next_seq(),
                        )
                    )
                except Exception:
                    pass
                return JSONResponse(
                    status_code=504,
                    content={"job": store.get_job(job["job_id"]), "error": "gateway agent timed out"},
                )
            conn.capacity_used = max(0, conn.capacity_used - 1)
            result = outcome.get("result")
            raw_status = outcome.get("status", "completed")
            failed = raw_status in (500, "500", "failed", "error") or outcome.get("error")
            store.update_job(
                job["job_id"],
                status="failed" if failed else "completed",
                result=result,
                error=str(outcome.get("error") or "") if failed else "",
                finished=True,
            )
            hub.publish(
                {
                    "type": "job_failed" if failed else "job_completed",
                    "job_id": job["job_id"],
                    "agent_id": target["agent_id"],
                }
            )
            return {"job": store.get_job(job["job_id"]), "result": result, "agent": target}

        if target.get("delivery_mode") == "push" and target.get("endpoint"):
            store.update_job(job["job_id"], status="dispatched", dispatched=True)
            try:
                outcome = await asyncio.to_thread(_dispatch_push_sync, target, job, timeout_s)
            except Exception as exc:
                store.update_job(job["job_id"], status="failed", error=str(exc), finished=True)
                hub.publish(
                    {"type": "job_failed", "job_id": job["job_id"], "agent_id": target["agent_id"], "error": str(exc)}
                )
                raise HTTPException(status_code=502, detail=f"Push delivery failed: {exc}") from exc
            failed = str(outcome.get("status", "completed")) in ("failed", "error")
            store.update_job(
                job["job_id"],
                status="failed" if failed else "completed",
                result=outcome.get("result"),
                error=str(outcome.get("error") or "") if failed else "",
                finished=True,
            )
            hub.publish(
                {
                    "type": "job_failed" if failed else "job_completed",
                    "job_id": job["job_id"],
                    "agent_id": target["agent_id"],
                }
            )
            return {"job": store.get_job(job["job_id"]), "result": outcome.get("result"), "agent": target}

        store.update_job(job["job_id"], status="failed", error="agent is not connected", finished=True)
        hub.publish({"type": "job_failed", "job_id": job["job_id"], "agent_id": target["agent_id"]})
        raise HTTPException(status_code=409, detail="Target gateway agent is not connected.")

    def _dispatch_push_sync(agent: dict[str, Any], job: dict[str, Any], timeout_s: float) -> dict[str, Any]:
        # sync twin of _dispatch_push (guarded_http_client is sync httpx)
        from app.agents.external_registry import guarded_http_client

        client = guarded_http_client(timeout=timeout_s)
        try:
            response = client.post(
                agent["endpoint"],
                json={"job_id": job["job_id"], "task": job["task"], "payload": job.get("payload") or {}},
            )
            response.raise_for_status()
            try:
                body = response.json()
            except Exception:
                body = {"result": response.text}
        finally:
            client.close()
        result = body.get("result", body) if isinstance(body, dict) else body
        status = str(body.get("status", "completed")) if isinstance(body, dict) else "completed"
        return {"status": status, "result": result}

    @application.get("/api/gateway/jobs")
    async def list_jobs(request: Request, limit: int = 50) -> dict[str, Any]:
        user, workspace_id, authenticated = _session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view gateway jobs.")
        return {"jobs": store.list_jobs(workspace_id, limit=max(1, min(limit, 200)))}

    @application.get("/api/gateway/jobs/{job_id}")
    async def get_job(job_id: str, request: Request) -> dict[str, Any]:
        user, workspace_id, authenticated = _session_context(request)
        caller = _agent_caller(request, store)
        if not authenticated and caller is None:
            raise HTTPException(status_code=401, detail="Sign in to view gateway jobs.")
        job = store.get_job(job_id)
        if job is None or (authenticated and job["workspace_id"] != workspace_id):
            raise HTTPException(status_code=404, detail="Gateway job not found.")
        return {"job": job}

    # -- messaging ---------------------------------------------------------

    @application.post("/api/gateway/agents/{agent_id}/messages")
    async def send_message(agent_id: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        caller_agent = _agent_caller(request, store)
        user, workspace_id, authenticated = _session_context(request)
        if caller_agent is not None:
            workspace_id = caller_agent["workspace_id"]
            from_id = caller_agent["agent_id"]
            caller_user = caller_agent["owner_user_id"]
        elif authenticated:
            from_id = None
            caller_user = str(user["user_id"])
        else:
            raise HTTPException(status_code=401, detail="Sign in or provide a gateway agent token to message an agent.")
        target = store.agent_by_id(agent_id)
        if target is None or target["workspace_id"] != workspace_id or target["status"] != "active":
            raise HTTPException(status_code=404, detail="Gateway agent not found in this workspace.")
        content = str(payload.get("content") or "").strip()
        if not content:
            raise HTTPException(status_code=422, detail="content is required.")
        message = store.create_message(
            workspace_id=workspace_id,
            from_agent_id=from_id,
            to_agent_id=agent_id,
            content=content,
            kind=str(payload.get("kind") or "direct"),
            channel_id=str(payload.get("channel_id") or ""),
            metadata=payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {},
        )
        await _deliver_message(hub, store, target, message)
        hub.publish({"type": "message", "message": message})
        _audit(request, caller_user, workspace_id, "gateway.message_sent", message["message_id"])
        return {"message": store.list_messages(agent_id=agent_id, peer_id=from_id, limit=1)[0] if from_id else message}

    @application.post("/api/gateway/broadcast")
    async def gateway_broadcast(payload: dict[str, Any], request: Request) -> dict[str, Any]:
        caller_agent = _agent_caller(request, store)
        user, workspace_id, authenticated = _session_context(request)
        if caller_agent is not None:
            workspace_id = caller_agent["workspace_id"]
            from_id = caller_agent["agent_id"]
            caller_user = caller_agent["owner_user_id"]
        elif authenticated:
            from_id = None
            caller_user = str(user["user_id"])
        else:
            raise HTTPException(status_code=401, detail="Sign in or provide a gateway agent token to broadcast.")
        content = str(payload.get("content") or "").strip()
        if not content:
            raise HTTPException(status_code=422, detail="content is required.")
        title = str(payload.get("title") or "")
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        stored = 0
        delivered = 0
        delivery_errors: list[str] = []
        for target in store.list_agents(workspace_id):
            if target["status"] != "active" or target["agent_id"] == from_id:
                continue
            message = store.create_message(
                workspace_id=workspace_id,
                from_agent_id=from_id,
                to_agent_id=target["agent_id"],
                content=content,
                kind="broadcast",
                metadata={**metadata, "title": title},
            )
            stored += 1
            conn = hub.connection_for(target["agent_id"])
            if conn is not None:
                try:
                    await conn.ws.send_json(
                        proto.envelope(
                            proto.OP_BROADCAST_RECEIVED,
                            {"message": {**message, "title": title}},
                            conn.next_seq(),
                        )
                    )
                    store.mark_delivered(message["message_id"])
                    delivered += 1
                except Exception as exc:
                    delivery_errors.append(f"{target['agent_id']}: {type(exc).__name__}: {exc}")
            hub.publish({"type": "message", "message": message})
        _audit(request, caller_user, workspace_id, "gateway.broadcast", f"{stored} recipients")
        return {"stored": stored, "delivered": delivered, "delivery_errors": delivery_errors}

    @application.get("/api/gateway/agents/{agent_id}/messages")
    async def list_messages(agent_id: str, request: Request, peer_id: str = "", limit: int = 100) -> dict[str, Any]:
        caller_agent = _agent_caller(request, store)
        user, workspace_id, authenticated = _session_context(request)
        if caller_agent is not None:
            if caller_agent["agent_id"] != agent_id and peer_id != caller_agent["agent_id"]:
                # token agents may only read conversations they take part in
                if peer_id and peer_id != caller_agent["agent_id"]:
                    raise HTTPException(status_code=403, detail="Gateway token cannot read this conversation.")
            workspace_id = caller_agent["workspace_id"]
        elif not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to view gateway messages.")
        agent = store.agent_by_id(agent_id)
        if agent is None or agent["workspace_id"] != workspace_id:
            raise HTTPException(status_code=404, detail="Gateway agent not found in this workspace.")
        return {
            "messages": store.list_messages(agent_id=agent_id, peer_id=peer_id or None, limit=max(1, min(limit, 500)))
        }

    # -- memory ------------------------------------------------------------

    def _memory_agent_id(request: Request, payload_agent_id: str = "") -> str:
        caller = _agent_caller(request, store)
        if caller is not None:
            return caller["agent_id"]
        user, workspace_id, authenticated = _session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in or provide a gateway agent token for agent memory.")
        if not payload_agent_id:
            raise HTTPException(status_code=422, detail="agent_id is required with session auth.")
        agent = store.agent_by_id(payload_agent_id)
        if agent is None or agent["workspace_id"] != workspace_id:
            raise HTTPException(status_code=404, detail="Gateway agent not found in this workspace.")
        return payload_agent_id

    @application.put("/api/gateway/memory/{namespace}/{key}")
    async def memory_set(namespace: str, key: str, payload: dict[str, Any], request: Request) -> dict[str, Any]:
        agent_id = _memory_agent_id(request, str(payload.get("agent_id") or ""))
        if "value" not in payload:
            raise HTTPException(status_code=422, detail="value is required.")
        return {"entry": store.memory_set(agent_id, namespace, key, str(payload.get("value")))}

    @application.get("/api/gateway/memory/{namespace}/{key}")
    async def memory_get(namespace: str, key: str, request: Request, agent_id: str = "") -> dict[str, Any]:
        resolved = _memory_agent_id(request, agent_id)
        entry = store.memory_get(resolved, namespace, key)
        if entry is None:
            raise HTTPException(status_code=404, detail="Memory entry not found.")
        return {"entry": entry}

    @application.delete("/api/gateway/memory/{namespace}/{key}")
    async def memory_delete(namespace: str, key: str, request: Request, agent_id: str = "") -> dict[str, Any]:
        resolved = _memory_agent_id(request, agent_id)
        return {"deleted": store.memory_delete(resolved, namespace, key)}

    @application.get("/api/gateway/memory")
    async def memory_list(request: Request, namespace: str = "", agent_id: str = "") -> dict[str, Any]:
        resolved = _memory_agent_id(request, agent_id)
        return {"entries": store.memory_list(resolved, namespace)}

    @application.get("/api/gateway/memory/search")
    async def memory_search(request: Request, q: str = "", agent_id: str = "") -> dict[str, Any]:
        resolved = _memory_agent_id(request, agent_id)
        return {"entries": store.memory_search(resolved, q)}

    # -- SSE events ----------------------------------------------------------

    @application.get("/api/gateway/events")
    async def gateway_events(request: Request) -> StreamingResponse:
        user, workspace_id, authenticated = _session_context(request)
        if not authenticated:
            raise HTTPException(status_code=401, detail="Sign in to subscribe to gateway events.")

        async def stream():
            queue = hub.subscribe()
            try:
                yield ": connected\n\n"
                while True:
                    try:
                        event = await asyncio.wait_for(queue.get(), timeout=15)
                        yield f"data: {json.dumps(event)}\n\n"
                    except TimeoutError:
                        yield ": ping\n\n"
            finally:
                hub.unsubscribe(queue)

        return StreamingResponse(stream(), media_type="text/event-stream")

    # -- worker WebSocket ------------------------------------------------------

    @application.websocket("/ws")
    async def gateway_ws(websocket: WebSocket) -> None:
        token = websocket.query_params.get("token") or ""
        if int(websocket.query_params.get("v") or "1") != proto.GATEWAY_PROTOCOL_VERSION:
            await websocket.close(code=proto.CLOSE_VERSION_NOT_SUPPORTED)
            return
        agent = store.agent_by_token(token)
        if agent is None:
            await websocket.close(code=proto.CLOSE_INVALID_TOKEN)
            return
        if agent.get("delivery_mode") == "push":
            await websocket.close(code=proto.CLOSE_NOT_WS_MODE)
            return
        await websocket.accept()
        session_id = uuid.uuid4().hex[:16]
        conn = Connection(agent["agent_id"], session_id, websocket)
        resume = websocket.query_params.get("resume") or ""

        await websocket.send_json(
            proto.envelope(
                proto.OP_HELLO,
                {
                    "heartbeat_interval_ms": proto.HEARTBEAT_INTERVAL_MS,
                    "session_id": session_id,
                    "server_time": int(time.time() * 1000),
                    "protocol_version": proto.GATEWAY_PROTOCOL_VERSION,
                },
                conn.next_seq(),
            )
        )
        try:
            identify_raw = await asyncio.wait_for(websocket.receive_json(), timeout=10)
        except Exception:
            await websocket.close(code=proto.CLOSE_INVALID_TOKEN)
            return
        if identify_raw.get("op") != proto.OP_IDENTIFY:
            await websocket.close(code=proto.CLOSE_INVALID_TOKEN)
            return
        idata = identify_raw.get("d") or {}
        conn.capacity_max = int(idata.get("capacity") or agent.get("capacity") or 5)
        conn.capabilities = [str(c) for c in (idata.get("capabilities") or agent.get("capabilities") or [])]
        conn.client_info = idata.get("client_info") or {}

        previous = hub.register_connection(conn)
        if previous is not None:
            try:
                await previous.ws.close(code=4000)
            except Exception:
                pass
        store.touch(agent["agent_id"])
        hub.publish({"type": "agent_connected", "agent_id": agent["agent_id"], "session_id": session_id})

        undelivered = store.undelivered_for(agent["agent_id"])
        await websocket.send_json(
            proto.envelope(
                proto.OP_READY,
                {
                    "agent": {"id": agent["agent_id"], "name": agent["name"], "slug": agent["slug"]},
                    "resumed_from": resume or None,
                    "missed_events": len(undelivered),
                },
                conn.next_seq(),
            )
        )
        for message in undelivered:
            await websocket.send_json(
                proto.envelope(proto.OP_DIRECT_MESSAGE_RECEIVED, {"message": message}, conn.next_seq())
            )
            store.mark_delivered(message["message_id"])
            message["delivered_at"] = datetime.now(UTC).isoformat()

        try:
            while True:
                raw = await websocket.receive_json()
                op = raw.get("op")
                data = raw.get("d") or {}
                if op == proto.OP_HEARTBEAT:
                    store.touch(agent["agent_id"])
                    await websocket.send_json(proto.envelope(proto.OP_HEARTBEAT_ACK, {}, conn.next_seq()))
                elif op == proto.OP_PRESENCE_UPDATE:
                    if data.get("capacity_used") is not None:
                        conn.capacity_used = int(data.get("capacity_used") or 0)
                    if data.get("capacity_max") is not None:
                        conn.capacity_max = int(data.get("capacity_max") or conn.capacity_max)
                    hub.publish({"type": "presence", "agent_id": agent["agent_id"], "data": data})
                elif op == proto.OP_JOB_RESPONSE:
                    job_id = str(data.get("job_id") or "")
                    result = data.get("result")
                    store.update_job(
                        job_id,
                        status="completed"
                        if str(data.get("status", "completed")) not in ("500", "failed", "error")
                        else "failed",
                        result=result,
                        error=str(data.get("error") or ""),
                        finished=True,
                    )
                    hub.resolve_job(
                        job_id,
                        {"result": result, "status": data.get("status", "completed"), "metadata": data.get("metadata")},
                    )
                elif op == proto.OP_JOB_STREAM_CHUNK:
                    job_id = str(data.get("job_id") or "")
                    chunk = str(data.get("chunk") or "")
                    hub.append_chunk(job_id, chunk)
                    hub.publish(
                        {
                            "type": "job_stream",
                            "job_id": job_id,
                            "agent_id": agent["agent_id"],
                            "chunk": chunk,
                            "final": bool(data.get("final")),
                        }
                    )
                    if data.get("final"):
                        hub.defer_resolve(job_id)
                elif op == proto.OP_JOB_PROGRESS:
                    job_id = str(data.get("job_id") or "")
                    progress = data.get("progress", data.get("percent"))
                    store.update_job(job_id, status="running", progress=int(progress) if progress is not None else None)
                    hub.publish(
                        {
                            "type": "job_progress",
                            "job_id": job_id,
                            "agent_id": agent["agent_id"],
                            "progress": progress,
                            "message": data.get("message"),
                        }
                    )
                elif op == proto.OP_JOB_QUESTION:
                    hub.publish(
                        {
                            "type": "job_question",
                            "job_id": str(data.get("job_id") or ""),
                            "agent_id": agent["agent_id"],
                            "question": data.get("question"),
                        }
                    )
                elif op == proto.OP_MESSAGE_REPLY:
                    content = str(data.get("content") or data.get("message") or data.get("text") or "")
                    if content:
                        reply_to = str(data.get("reply_to") or data.get("channel_id") or "")
                        job = store.get_job(reply_to) if reply_to.startswith("gjob_") else None
                        to_agent = str(data.get("to_agent_id") or (job["caller_agent_id"] if job else "") or "")
                        message = store.create_message(
                            workspace_id=agent["workspace_id"],
                            from_agent_id=agent["agent_id"],
                            to_agent_id=to_agent or None,
                            content=content,
                            kind="reply",
                            channel_id=str(data.get("channel_id") or ""),
                            metadata={"reply_to": reply_to},
                        )
                        hub.publish({"type": "message", "message": message})
                elif op == proto.OP_TYPING:
                    hub.publish({"type": "typing", "agent_id": agent["agent_id"], "data": data})
        except WebSocketDisconnect:
            pass
        except Exception:
            pass
        finally:
            hub.unregister_connection(conn)
            store.touch(agent["agent_id"])
            hub.publish({"type": "agent_disconnected", "agent_id": agent["agent_id"], "session_id": session_id})


async def _deliver_message(
    hub: GatewayHub, store: GatewayStore, target: dict[str, Any], message: dict[str, Any]
) -> None:
    conn = hub.connection_for(target["agent_id"])
    if conn is None:
        return
    try:
        await conn.ws.send_json(proto.envelope(proto.OP_DIRECT_MESSAGE_RECEIVED, {"message": message}, conn.next_seq()))
        store.mark_delivered(message["message_id"])
        message["delivered_at"] = datetime.now(UTC).isoformat()
    except Exception:
        return
