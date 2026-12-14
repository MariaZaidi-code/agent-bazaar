from __future__ import annotations

import json
import threading
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.db import connect
from app.schemas import BaseMessage, TaskResult, TraceEvent, utcnow


class TraceStore:
    def __init__(self, path: Path) -> None:
        self.path = path
        self._lock = threading.RLock()
        self._connection = connect(path)
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS trace_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                seq INTEGER NOT NULL,
                timestamp TEXT NOT NULL,
                event_type TEXT NOT NULL,
                actor TEXT NOT NULL,
                summary TEXT NOT NULL,
                data_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_trace_task ON trace_events(task_id, seq);
            CREATE TABLE IF NOT EXISTS task_results (
                task_id TEXT PRIMARY KEY,
                task TEXT NOT NULL,
                status TEXT NOT NULL,
                result_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                owner_user_id TEXT NOT NULL DEFAULT 'user_demo',
                owner_workspace_id TEXT NOT NULL DEFAULT 'ws_demo'
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT,
                kind TEXT NOT NULL,
                sender TEXT NOT NULL,
                recipient TEXT,
                timestamp TEXT NOT NULL,
                payload_json TEXT NOT NULL
            );
            """
        )
        self._connection.commit()
        columns = {str(row["name"]) for row in self._connection.execute("PRAGMA table_info(task_results)").fetchall()}
        for name, definition in (
            ("owner_user_id", "TEXT NOT NULL DEFAULT 'user_demo'"),
            ("owner_workspace_id", "TEXT NOT NULL DEFAULT 'ws_demo'"),
        ):
            if name not in columns:
                self._connection.execute(f"ALTER TABLE task_results ADD COLUMN {name} {definition}")
        self._connection.execute(
            "CREATE INDEX IF NOT EXISTS idx_task_results_owner_created "
            "ON task_results(owner_user_id, owner_workspace_id, created_at DESC)"
        )
        self._connection.commit()

    def add_event(
        self,
        task_id: str,
        event_type: str,
        actor: str,
        summary: str,
        data: dict[str, Any] | None = None,
    ) -> TraceEvent:
        timestamp = utcnow()
        with self._lock:
            row = self._connection.execute(
                "SELECT COALESCE(MAX(seq), 0) AS seq FROM trace_events WHERE task_id = ?",
                (task_id,),
            ).fetchone()
            seq = int(row["seq"]) + 1
            self._connection.execute(
                """
                INSERT INTO trace_events
                    (task_id, seq, timestamp, event_type, actor, summary, data_json)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    seq,
                    timestamp.isoformat(),
                    event_type,
                    actor,
                    summary,
                    json.dumps(data or {}, default=str),
                ),
            )
            self._connection.commit()
        return TraceEvent(
            task_id=task_id,
            seq=seq,
            timestamp=timestamp,
            event_type=event_type,
            actor=actor,
            summary=summary,
            data=data or {},
        )

    def events(self, task_id: str) -> list[TraceEvent]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM trace_events WHERE task_id = ? ORDER BY seq", (task_id,)
            ).fetchall()
        events = []
        for row in rows:
            events.append(
                TraceEvent(
                    task_id=row["task_id"],
                    seq=row["seq"],
                    timestamp=datetime.fromisoformat(row["timestamp"]),
                    event_type=row["event_type"],
                    actor=row["actor"],
                    summary=row["summary"],
                    data=json.loads(row["data_json"]),
                )
            )
        return events

    def save_result(self, result: TaskResult) -> None:
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO task_results (task_id, task, status, result_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(task_id) DO UPDATE SET
                    task = excluded.task,
                    status = excluded.status,
                    result_json = excluded.result_json,
                    created_at = excluded.created_at
                """,
                (
                    result.task_id,
                    result.task,
                    result.status.value,
                    result.model_dump_json(),
                    result.created_at.isoformat(),
                ),
            )
            self._connection.commit()

    def set_owner(self, task_id: str, owner_user_id: str, owner_workspace_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "UPDATE task_results SET owner_user_id = ?, owner_workspace_id = ? WHERE task_id = ?",
                (owner_user_id, owner_workspace_id, task_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def recover_legacy_owners(self, owners: dict[str, tuple[str, str]]) -> int:
        recovered = 0
        with self._lock:
            for task_id, (user_id, workspace_id) in owners.items():
                cursor = self._connection.execute(
                    "UPDATE task_results SET owner_user_id = ?, owner_workspace_id = ? "
                    "WHERE task_id = ? AND owner_user_id = 'user_demo' AND owner_workspace_id = 'ws_demo'",
                    (user_id, workspace_id, task_id),
                )
                recovered += cursor.rowcount
            self._connection.commit()
        return recovered

    def owner(self, task_id: str) -> tuple[str, str] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT owner_user_id, owner_workspace_id FROM task_results WHERE task_id = ?", (task_id,)
            ).fetchone()
        return (str(row["owner_user_id"]), str(row["owner_workspace_id"])) if row else None

    def delete_result(self, task_id: str, owner_user_id: str, owner_workspace_id: str) -> bool:
        """Owner-scoped purge of one task's memory: result + messages + trace events."""
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM task_results WHERE task_id = ? AND owner_user_id = ? AND owner_workspace_id = ?",
                (task_id, owner_user_id, owner_workspace_id),
            )
            if not cursor.rowcount:
                return False
            self._connection.execute("DELETE FROM messages WHERE task_id = ?", (task_id,))
            self._connection.execute("DELETE FROM trace_events WHERE task_id = ?", (task_id,))
            self._connection.commit()
        return True

    def get_result(
        self, task_id: str, owner_user_id: str | None = None, owner_workspace_id: str | None = None
    ) -> TaskResult | None:
        with self._lock:
            if owner_user_id is not None and owner_workspace_id is not None:
                row = self._connection.execute(
                    "SELECT result_json FROM task_results "
                    "WHERE task_id = ? AND owner_user_id = ? AND owner_workspace_id = ?",
                    (task_id, owner_user_id, owner_workspace_id),
                ).fetchone()
            else:
                row = self._connection.execute(
                    "SELECT result_json FROM task_results WHERE task_id = ?", (task_id,)
                ).fetchone()
        if row is None:
            return None
        return TaskResult.model_validate_json(row["result_json"])

    def list_results(
        self, limit: int = 20, owner_user_id: str | None = None, owner_workspace_id: str | None = None
    ) -> list[dict[str, Any]]:
        with self._lock:
            if owner_user_id is not None and owner_workspace_id is not None:
                rows = self._connection.execute(
                    "SELECT task_id, task, status, created_at FROM task_results "
                    "WHERE owner_user_id = ? AND owner_workspace_id = ? ORDER BY created_at DESC LIMIT ?",
                    (owner_user_id, owner_workspace_id, limit),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    "SELECT task_id, task, status, created_at FROM task_results ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(row) for row in rows]

    def result_rows(
        self,
        limit: int = 2000,
        owner_user_id: str | None = None,
        owner_workspace_id: str | None = None,
    ) -> list[dict[str, Any]]:
        with self._lock:
            if owner_user_id is not None and owner_workspace_id is not None:
                rows = self._connection.execute(
                    "SELECT task_id, task, status, result_json, created_at FROM task_results "
                    "WHERE owner_user_id = ? AND owner_workspace_id = ? ORDER BY created_at DESC LIMIT ?",
                    (owner_user_id, owner_workspace_id, limit),
                ).fetchall()
            else:
                rows = self._connection.execute(
                    "SELECT task_id, task, status, result_json, created_at FROM task_results "
                    "ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [dict(row) for row in rows]

    def log_message(self, message: BaseMessage, task_id: str | None = None) -> None:
        payload = message.model_dump(mode="json")
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO messages (task_id, kind, sender, recipient, timestamp, payload_json)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    task_id,
                    message.kind,
                    message.sender,
                    message.recipient,
                    message.timestamp.isoformat(),
                    json.dumps(payload, default=str),
                ),
            )
            self._connection.commit()

    def messages(self, task_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT payload_json FROM messages WHERE task_id = ? ORDER BY id", (task_id,)
            ).fetchall()
        return [json.loads(row["payload_json"]) for row in rows]
