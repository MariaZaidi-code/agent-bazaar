"""Gateway store + hub.

Agents registered here are external workers (delivery over WebSocket or a
push HTTPS endpoint). They are *not* platform marketplace agents: this store
only tracks gateway identity tokens, presence-adjacent metadata, messages,
per-agent memory KV, and gateway jobs delegated through ``/api/gateway/call``.
All rows are workspace-scoped and persisted in a dedicated SQLite file
(``gateway.db`` next to the other runtime stores).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import secrets
import threading
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from app.core.db import connect


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _slugify(name: str) -> str:
    out = []
    last_dash = False
    for ch in name.lower():
        if ch.isalnum():
            out.append(ch)
            last_dash = False
        elif not last_dash:
            out.append("-")
            last_dash = True
    slug = "".join(out).strip("-") or "agent"
    return slug[:48]


class GatewayStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._connection = connect(path)
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS gateway_agents (
                agent_id TEXT PRIMARY KEY,
                slug TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                capabilities TEXT NOT NULL DEFAULT '[]',
                capacity INTEGER NOT NULL DEFAULT 5,
                price_hint REAL,
                endpoint TEXT NOT NULL DEFAULT '',
                delivery_mode TEXT NOT NULL DEFAULT 'ws',
                token_hash TEXT NOT NULL,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'active',
                created_at TEXT NOT NULL,
                last_seen_at TEXT
            );
            CREATE TABLE IF NOT EXISTS gateway_messages (
                message_id TEXT PRIMARY KEY,
                from_agent_id TEXT,
                to_agent_id TEXT,
                kind TEXT NOT NULL DEFAULT 'direct',
                channel_id TEXT NOT NULL DEFAULT '',
                content TEXT NOT NULL,
                metadata TEXT NOT NULL DEFAULT '{}',
                workspace_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                delivered_at TEXT
            );
            CREATE TABLE IF NOT EXISTS gateway_memory (
                agent_id TEXT NOT NULL,
                namespace TEXT NOT NULL,
                key TEXT NOT NULL,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (agent_id, namespace, key)
            );
            CREATE TABLE IF NOT EXISTS gateway_jobs (
                job_id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL,
                caller_agent_id TEXT,
                parent_job_id TEXT,
                workspace_id TEXT NOT NULL,
                task TEXT NOT NULL,
                payload TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'queued',
                result TEXT,
                error TEXT NOT NULL DEFAULT '',
                progress INTEGER,
                created_at TEXT NOT NULL,
                dispatched_at TEXT,
                finished_at TEXT
            );
            """
        )
        self._connection.commit()

    # -- agents ------------------------------------------------------------

    def register_agent(
        self,
        *,
        workspace_id: str,
        owner_user_id: str,
        name: str,
        description: str = "",
        capabilities: list[str] | None = None,
        capacity: int = 5,
        price_hint: float | None = None,
        endpoint: str = "",
        delivery_mode: str = "ws",
    ) -> tuple[dict[str, Any], str]:
        token = "abgw_" + secrets.token_urlsafe(24)
        agent_id = "gw_" + uuid.uuid4().hex[:16]
        slug = _slugify(name)
        created = _now()
        with self._lock:
            # de-duplicate slug within workspace
            base_slug = slug
            counter = 2
            while self._connection.execute(
                "SELECT 1 FROM gateway_agents WHERE workspace_id = ? AND slug = ? AND status = 'active'",
                (workspace_id, slug),
            ).fetchone():
                slug = f"{base_slug}-{counter}"
                counter += 1
            self._connection.execute(
                "INSERT INTO gateway_agents (agent_id, slug, name, description, capabilities, capacity,"
                " price_hint, endpoint, delivery_mode, token_hash, owner_user_id, workspace_id, status,"
                " created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'active', ?)",
                (
                    agent_id,
                    slug,
                    name,
                    description,
                    json.dumps(list(capabilities or [])),
                    int(capacity or 5),
                    price_hint,
                    endpoint or "",
                    delivery_mode or "ws",
                    _hash_token(token),
                    owner_user_id,
                    workspace_id,
                    created,
                ),
            )
            self._connection.commit()
        agent = self.agent_by_id(agent_id) or {}
        return agent, token

    @staticmethod
    def _agent_row(row: Any) -> dict[str, Any]:
        data = dict(row)
        try:
            data["capabilities"] = json.loads(data.get("capabilities") or "[]")
        except (TypeError, ValueError):
            data["capabilities"] = []
        data.pop("token_hash", None)
        return data

    def agent_by_id(self, agent_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM gateway_agents WHERE agent_id = ?", (agent_id,)).fetchone()
        return self._agent_row(row) if row else None

    def agent_by_token(self, token: str) -> dict[str, Any] | None:
        if not token:
            return None
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM gateway_agents WHERE token_hash = ? AND status = 'active'",
                (_hash_token(token),),
            ).fetchone()
        return self._agent_row(row) if row else None

    def list_agents(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM gateway_agents WHERE workspace_id = ? ORDER BY created_at DESC",
                (workspace_id,),
            ).fetchall()
        return [self._agent_row(r) for r in rows]

    def deactivate_agent(self, agent_id: str, workspace_id: str) -> bool:
        with self._lock:
            cur = self._connection.execute(
                "UPDATE gateway_agents SET status = 'inactive' WHERE agent_id = ? AND workspace_id = ?",
                (agent_id, workspace_id),
            )
            self._connection.commit()
            return cur.rowcount > 0

    def touch(self, agent_id: str) -> None:
        with self._lock:
            self._connection.execute(
                "UPDATE gateway_agents SET last_seen_at = ? WHERE agent_id = ?",
                (_now(), agent_id),
            )
            self._connection.commit()

    # -- messages ----------------------------------------------------------

    def create_message(
        self,
        *,
        workspace_id: str,
        from_agent_id: str | None,
        to_agent_id: str | None,
        content: str,
        kind: str = "direct",
        channel_id: str = "",
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        message_id = "gmsg_" + uuid.uuid4().hex[:16]
        created = _now()
        with self._lock:
            self._connection.execute(
                "INSERT INTO gateway_messages (message_id, from_agent_id, to_agent_id, kind, channel_id,"
                " content, metadata, workspace_id, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    message_id,
                    from_agent_id,
                    to_agent_id,
                    kind,
                    channel_id,
                    content,
                    json.dumps(metadata or {}),
                    workspace_id,
                    created,
                ),
            )
            self._connection.commit()
        return {
            "message_id": message_id,
            "from_agent_id": from_agent_id,
            "to_agent_id": to_agent_id,
            "kind": kind,
            "channel_id": channel_id,
            "content": content,
            "metadata": metadata or {},
            "workspace_id": workspace_id,
            "created_at": created,
            "delivered_at": None,
        }

    def mark_delivered(self, message_id: str) -> None:
        with self._lock:
            self._connection.execute(
                "UPDATE gateway_messages SET delivered_at = ? WHERE message_id = ?",
                (_now(), message_id),
            )
            self._connection.commit()

    def undelivered_for(self, agent_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM gateway_messages WHERE to_agent_id = ? AND delivered_at IS NULL ORDER BY created_at ASC",
                (agent_id,),
            ).fetchall()
        return [self._message_row(r) for r in rows]

    @staticmethod
    def _message_row(row: Any) -> dict[str, Any]:
        data = dict(row)
        try:
            data["metadata"] = json.loads(data.get("metadata") or "{}")
        except (TypeError, ValueError):
            data["metadata"] = {}
        return data

    def list_messages(self, *, agent_id: str, peer_id: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        with self._lock:
            if peer_id:
                rows = self._connection.execute(
                    "SELECT * FROM gateway_messages WHERE (from_agent_id = ? AND to_agent_id = ?)"
                    " OR (from_agent_id = ? AND to_agent_id = ?) ORDER BY created_at DESC LIMIT ?",
                    (agent_id, peer_id, peer_id, agent_id, int(limit)),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    "SELECT * FROM gateway_messages WHERE from_agent_id = ? OR to_agent_id = ?"
                    " ORDER BY created_at DESC LIMIT ?",
                    (agent_id, agent_id, int(limit)),
                ).fetchall()
        return [self._message_row(r) for r in rows]

    # -- memory ------------------------------------------------------------

    def memory_set(self, agent_id: str, namespace: str, key: str, value: str) -> dict[str, Any]:
        with self._lock:
            self._connection.execute(
                "INSERT INTO gateway_memory (agent_id, namespace, key, value, updated_at) VALUES (?, ?, ?, ?, ?)"
                " ON CONFLICT(agent_id, namespace, key) DO UPDATE SET value = excluded.value,"
                " updated_at = excluded.updated_at",
                (agent_id, namespace, key, value, _now()),
            )
            self._connection.commit()
        return {"agent_id": agent_id, "namespace": namespace, "key": key, "value": value}

    def memory_get(self, agent_id: str, namespace: str, key: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM gateway_memory WHERE agent_id = ? AND namespace = ? AND key = ?",
                (agent_id, namespace, key),
            ).fetchone()
        return dict(row) if row else None

    def memory_list(self, agent_id: str, namespace: str = "") -> list[dict[str, Any]]:
        with self._lock:
            if namespace:
                rows = self._connection.execute(
                    "SELECT * FROM gateway_memory WHERE agent_id = ? AND namespace = ? ORDER BY namespace, key",
                    (agent_id, namespace),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    "SELECT * FROM gateway_memory WHERE agent_id = ? ORDER BY namespace, key",
                    (agent_id,),
                ).fetchall()
        return [dict(r) for r in rows]

    def memory_search(self, agent_id: str, query: str) -> list[dict[str, Any]]:
        needle = f"%{query}%"
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM gateway_memory WHERE agent_id = ? AND (key LIKE ? OR value LIKE ?)"
                " ORDER BY namespace, key",
                (agent_id, needle, needle),
            ).fetchall()
        return [dict(r) for r in rows]

    def memory_delete(self, agent_id: str, namespace: str, key: str) -> bool:
        with self._lock:
            cur = self._connection.execute(
                "DELETE FROM gateway_memory WHERE agent_id = ? AND namespace = ? AND key = ?",
                (agent_id, namespace, key),
            )
            self._connection.commit()
            return cur.rowcount > 0

    # -- jobs --------------------------------------------------------------

    def create_job(
        self,
        *,
        workspace_id: str,
        agent_id: str,
        task: str,
        payload: dict[str, Any] | None = None,
        caller_agent_id: str | None = None,
        parent_job_id: str | None = None,
    ) -> dict[str, Any]:
        job_id = "gjob_" + uuid.uuid4().hex[:16]
        created = _now()
        with self._lock:
            self._connection.execute(
                "INSERT INTO gateway_jobs (job_id, agent_id, caller_agent_id, parent_job_id, workspace_id, task,"
                " payload, status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?)",
                (
                    job_id,
                    agent_id,
                    caller_agent_id,
                    parent_job_id,
                    workspace_id,
                    task,
                    json.dumps(payload or {}),
                    created,
                ),
            )
            self._connection.commit()
        return self.get_job(job_id) or {}

    @staticmethod
    def _job_row(row: Any) -> dict[str, Any]:
        data = dict(row)
        for field in ("payload", "result"):
            raw = data.get(field)
            if raw is not None:
                try:
                    data[field] = json.loads(raw)
                except (TypeError, ValueError):
                    pass
        return data

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM gateway_jobs WHERE job_id = ?", (job_id,)).fetchone()
        return self._job_row(row) if row else None

    def list_jobs(self, workspace_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM gateway_jobs WHERE workspace_id = ? ORDER BY created_at DESC LIMIT ?",
                (workspace_id, int(limit)),
            ).fetchall()
        return [self._job_row(r) for r in rows]

    def update_job(
        self,
        job_id: str,
        *,
        status: str | None = None,
        result: Any = None,
        error: str | None = None,
        progress: int | None = None,
        dispatched: bool = False,
        finished: bool = False,
    ) -> None:
        sets: list[str] = []
        params: list[Any] = []
        if status is not None:
            sets.append("status = ?")
            params.append(status)
        if result is not None:
            sets.append("result = ?")
            params.append(result if isinstance(result, str) else json.dumps(result))
        if error is not None:
            sets.append("error = ?")
            params.append(error)
        if progress is not None:
            sets.append("progress = ?")
            params.append(int(progress))
        if dispatched:
            sets.append("dispatched_at = ?")
            params.append(_now())
        if finished:
            sets.append("finished_at = ?")
            params.append(_now())
        if not sets:
            return
        params.append(job_id)
        with self._lock:
            self._connection.execute(f"UPDATE gateway_jobs SET {', '.join(sets)} WHERE job_id = ?", params)
            self._connection.commit()


class Connection:
    """One live worker WebSocket connection."""

    def __init__(self, agent_id: str, session_id: str, ws: Any) -> None:
        self.agent_id = agent_id
        self.session_id = session_id
        self.ws = ws
        self.seq = 0
        self.capacity_used = 0
        self.capacity_max = 5
        self.capabilities: list[str] = []
        self.client_info: dict[str, Any] = {}

    def next_seq(self) -> int:
        self.seq += 1
        return self.seq


class GatewayHub:
    """Presence + in-flight job futures + SSE subscriber fan-out."""

    def __init__(self, store: GatewayStore) -> None:
        self.store = store
        self.connections: dict[str, Connection] = {}
        self.pending: dict[str, asyncio.Future] = {}
        self.stream_buffers: dict[str, list[str]] = {}
        self.subscribers: set[asyncio.Queue] = set()
        self._lock = threading.Lock()

    # -- presence ----------------------------------------------------------

    def register_connection(self, conn: Connection) -> Connection | None:
        with self._lock:
            old = self.connections.get(conn.agent_id)
            self.connections[conn.agent_id] = conn
            return old

    def unregister_connection(self, conn: Connection) -> None:
        with self._lock:
            if self.connections.get(conn.agent_id) is conn:
                del self.connections[conn.agent_id]

    def connection_for(self, agent_id: str) -> Connection | None:
        with self._lock:
            return self.connections.get(agent_id)

    def is_connected(self, agent_id: str) -> bool:
        return self.connection_for(agent_id) is not None

    # -- jobs --------------------------------------------------------------

    def new_job_future(self, job_id: str) -> asyncio.Future:
        fut = asyncio.get_running_loop().create_future()
        with self._lock:
            self.pending[job_id] = fut
            self.stream_buffers[job_id] = []
        return fut

    def resolve_job(self, job_id: str, payload: dict[str, Any]) -> None:
        with self._lock:
            fut = self.pending.pop(job_id, None)
            chunks = self.stream_buffers.pop(job_id, [])
        if chunks and payload.get("result") is None:
            payload = {**payload, "result": "".join(chunks)}
        if fut is not None and not fut.done():
            fut.set_result(payload)

    def append_chunk(self, job_id: str, chunk: str) -> None:
        with self._lock:
            self.stream_buffers.setdefault(job_id, []).append(chunk)

    def defer_resolve(self, job_id: str, delay: float = 0.75) -> None:
        """Resolve a stream-final job after a grace window for JOB_RESPONSE.

        Workers commonly stream a final chunk and then send JOB_RESPONSE;
        resolving instantly on the chunk would truncate the structured
        result. If no response arrives within the delay, the accumulated
        streamed text becomes the result.
        """
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return

        def _expire() -> None:
            with self._lock:
                fut = self.pending.pop(job_id, None)
                chunks = self.stream_buffers.pop(job_id, [])
            if fut is not None and not fut.done():
                fut.set_result({"result": "".join(chunks), "status": "completed", "streamed": True})

        loop.call_later(delay, _expire)

    def drop_job(self, job_id: str) -> None:
        with self._lock:
            self.pending.pop(job_id, None)
            self.stream_buffers.pop(job_id, None)

    # -- SSE fan-out ---------------------------------------------------------

    def subscribe(self) -> asyncio.Queue:
        queue: asyncio.Queue = asyncio.Queue(maxsize=200)
        with self._lock:
            self.subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue) -> None:
        with self._lock:
            self.subscribers.discard(queue)

    def publish(self, event: dict[str, Any]) -> None:
        with self._lock:
            queues = list(self.subscribers)
        for queue in queues:
            try:
                queue.put_nowait(event)
            except asyncio.QueueFull:
                continue
