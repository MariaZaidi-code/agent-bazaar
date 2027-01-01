from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import smtplib
import threading
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.core.db import connect

SESSION_COOKIE = "ab_session"
WORKSPACE_COOKIE = "ab_workspace"
GUEST_COOKIE = "ab_guest"
DEMO_USER_ID = "user_demo"
DEMO_WORKSPACE_ID = "ws_demo"
# Summary of the seeded marketplace weather agent. It deliberately avoids a
# "forecast for <place>" phrasing: the run prompt decomposes purpose and
# request together, so a location inside the purpose would shadow the user's
# real location in the deterministic planner.
ALIGNED_WEATHER_SUMMARY = "Get a current forecast and a short, practical explanation of the conditions."
SESSION_DAYS = 30


def utcnow() -> datetime:
    return datetime.now(UTC)


def iso(value: datetime | None = None) -> str:
    return (value or utcnow()).isoformat()


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii")


def unb64(value: str) -> bytes:
    return base64.urlsafe_b64decode(value.encode("ascii"))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    rounds = 210_000
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, rounds)
    return f"pbkdf2_sha256${rounds}${b64(salt)}${b64(digest)}"


def verify_password(password: str, encoded: str) -> bool:
    try:
        algorithm, rounds, salt, digest = encoded.split("$", 3)
        if algorithm != "pbkdf2_sha256":
            return False
        expected = unb64(digest)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), unb64(salt), int(rounds))
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def encrypt_secret(secret: bytes, plaintext: str) -> str:
    nonce = secrets.token_bytes(16)
    cipher = _xor_stream(secret, nonce, plaintext.encode("utf-8"))
    tag = hmac.new(secret, nonce + cipher, hashlib.sha256).digest()
    return f"v1${b64(nonce)}${b64(cipher)}${b64(tag)}"


def decrypt_secret(secret: bytes, payload: str) -> str:
    try:
        version, nonce, cipher, tag = payload.split("$", 3)
        if version != "v1":
            raise ValueError("unsupported secret version")
        nonce_bytes = unb64(nonce)
        cipher_bytes = unb64(cipher)
        expected = hmac.new(secret, nonce_bytes + cipher_bytes, hashlib.sha256).digest()
        if not hmac.compare_digest(expected, unb64(tag)):
            raise ValueError("secret integrity check failed")
        return _xor_stream(secret, nonce_bytes, cipher_bytes).decode("utf-8")
    except (ValueError, TypeError) as exc:
        raise ValueError("stored credential could not be decrypted") from exc


def _xor_stream(secret: bytes, nonce: bytes, data: bytes) -> bytes:
    output = bytearray()
    counter = 0
    while len(output) < len(data):
        block = hashlib.sha256(secret + nonce + counter.to_bytes(8, "big")).digest()
        output.extend(block)
        counter += 1
    return bytes(left ^ right for left, right in zip(data, output, strict=False))


def pdf_document(title: str, lines: list[str]) -> bytes:
    escaped_title = _pdf_text(title)
    body = [f"BT /F1 16 Tf 50 780 Td ({escaped_title}) Tj ET"]
    y = 752
    for line in lines:
        for chunk in _wrap_pdf_line(line):
            body.append(f"BT /F1 10 Tf 50 {y} Td ({_pdf_text(chunk)}) Tj ET")
            y -= 14
            if y < 50:
                break
        if y < 50:
            break
    content = "\n".join(body).encode("latin-1", "replace")
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        b"<< /Length " + str(len(content)).encode() + b" >>\nstream\n" + content + b"\nendstream",
    ]
    output = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(output))
        output.extend(f"{index} 0 obj\n".encode())
        output.extend(obj)
        output.extend(b"\nendobj\n")
    xref = len(output)
    output.extend(f"xref\n0 {len(objects) + 1}\n".encode())
    output.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        output.extend(f"{offset:010d} 00000 n \n".encode())
    output.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(output)


def _pdf_text(value: str) -> str:
    return (
        str(value)
        .replace("\\", "\\\\")
        .replace("(", "\\(")
        .replace(")", "\\)")
        .replace("\r", " ")
        .replace("\n", " ")
        .encode("latin-1", "replace")
        .decode("latin-1")
    )


def _wrap_pdf_line(value: str, width: int = 92) -> list[str]:
    words = str(value).split()
    lines: list[str] = []
    current: list[str] = []
    length = 0
    for word in words:
        if length + len(word) + 1 > width and current:
            lines.append(" ".join(current))
            current = []
            length = 0
        current.append(word)
        length += len(word) + 1
    lines.append(" ".join(current) or " ")
    return lines


def tool_preview_svg(
    name: str,
    capability: str,
    provider_id: str,
    trust: float,
    status: str = "healthy",
) -> str:
    from html import escape

    safe_name = escape(name)
    safe_capability = escape(capability)
    safe_provider = escape(provider_id)
    safe_status = escape(status)
    bar = max(4, min(100, round(float(trust) * 100)))
    sans = "ui-sans-serif,system-ui,sans-serif"
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 360" '
        f'role="img" aria-label="Preview of {safe_name}">\n'
        "  <defs>\n"
        '    <linearGradient id="g" x1="0" y1="0" x2="1" y2="1">\n'
        '      <stop offset="0" stop-color="#1d47c4"/>'
        '<stop offset="1" stop-color="#121a33"/>\n'
        "    </linearGradient>\n"
        "  </defs>\n"
        '  <rect width="640" height="360" rx="18" fill="#121316"/>\n'
        '  <rect x="0" y="0" width="640" height="44" rx="18" fill="#1b1d22"/>\n'
        '  <rect x="0" y="26" width="640" height="18" fill="#1b1d22"/>\n'
        '  <circle cx="24" cy="22" r="5" fill="#ff6159"/>'
        '<circle cx="42" cy="22" r="5" fill="#ffbd2e"/>'
        '<circle cx="60" cy="22" r="5" fill="#28c840"/>\n'
        '  <text x="320" y="27" text-anchor="middle" fill="#8b909a" '
        'font-family="ui-monospace,monospace" font-size="12">'
        f"service / {safe_provider}</text>\n"
        '  <rect x="24" y="64" width="592" height="196" rx="14" fill="url(#g)"/>\n'
        '  <g fill="#ffffff" opacity="0.95">\n'
        '    <rect x="48" y="88" width="26" height="26" rx="6"/>'
        '<rect x="86" y="88" width="26" height="26" rx="6"/>\n'
        '    <rect x="48" y="126" width="26" height="26" rx="6"/>'
        '<rect x="86" y="126" width="26" height="26" rx="6"/>\n'
        "  </g>\n"
        f'  <text x="132" y="112" fill="#ffffff" font-family="{sans}" '
        f'font-size="26" font-weight="700">{safe_name}</text>\n'
        f'  <text x="132" y="140" fill="#c9d6ff" font-family="{sans}" '
        f'font-size="14">{safe_capability}</text>\n'
        '  <rect x="132" y="160" width="420" height="10" rx="5" '
        'fill="#ffffff" opacity="0.22"/>\n'
        f'  <rect x="132" y="160" width="{round(4.2 * bar)}" height="10" '
        'rx="5" fill="#7cf5b1"/>\n'
        f'  <text x="132" y="196" fill="#e8ecff" font-family="{sans}" '
        f'font-size="13">Trust {round(float(trust) * 100)}% · {safe_status}</text>\n'
        f'  <text x="132" y="222" fill="#aeb9d6" font-family="{sans}" '
        'font-size="12">Inputs, checks and example calls are shown in the '
        "tool page.</text>\n"
        f'  <text x="24" y="304" fill="#8b909a" font-family="{sans}" '
        'font-size="13">Agent Bazaar preview</text>\n'
        f'  <text x="24" y="330" fill="#5f6673" font-family="{sans}" '
        'font-size="12">Illustrative preview generated from catalogue metadata.</text>\n'
        "</svg>"
    )


def _send_email(config: dict[str, Any], recipient: str, subject: str, body: str) -> bool:
    host = str(config.get("host") or "")
    if not host:
        return False
    message = EmailMessage()
    message["Subject"] = f"Agent Bazaar: {subject}"
    message["From"] = str(config.get("from") or config.get("user") or "notifications@agent-bazaar.local")
    message["To"] = recipient
    message.set_content(body)
    try:
        with smtplib.SMTP(host, int(config.get("port") or 587), timeout=5) as server:
            if config.get("starttls", True):
                server.starttls()
            username = str(config.get("user") or "")
            password = str(config.get("password") or "")
            if username and password:
                server.login(username, password)
            server.send_message(message)
    except (OSError, smtplib.SMTPException):
        return False
    return True


def validate_webhook_url(url: str) -> None:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        raise ValueError("Webhook URLs must start with http:// or https://.")
    host = parsed.hostname
    if not host:
        raise ValueError("Webhook URL host required.")
    import ipaddress
    import socket

    blocked_strings = {"169.254.169.254", "169.254.170.2", "::ffff:169.254.169.254"}
    addresses: list[Any] = []
    try:
        addresses.append(ipaddress.ip_address(host))
    except ValueError:
        try:
            infos = socket.getaddrinfo(host, None)
        except socket.gaierror as exc:
            raise ValueError("Webhook URL host could not be resolved.") from exc
        for info in infos:
            try:
                addresses.append(ipaddress.ip_address(info[4][0]))
            except ValueError:
                continue
        if not addresses:
            raise ValueError("Webhook URL host could not be resolved.") from None
    for ip in addresses:
        if (
            ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_reserved
            or ip.is_multicast
            or str(ip) in blocked_strings
        ):
            raise ValueError("Webhook URL points to a blocked address.")
    if host.lower() in {"localhost", "localhost.localdomain"}:
        raise ValueError("Webhook URL points to a blocked address.")


class PlatformStore:
    def __init__(self, path: Path, smtp: dict[str, Any] | None = None) -> None:
        self.path = path
        self.smtp = smtp or {}
        self._lock = threading.RLock()
        self._connection = connect(path)
        self._connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS platform_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS users (
                user_id TEXT PRIMARY KEY,
                email TEXT NOT NULL UNIQUE,
                display_name TEXT NOT NULL,
                password_hash TEXT NOT NULL,
                is_admin INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token TEXT PRIMARY KEY,
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workspaces (
                workspace_id TEXT PRIMARY KEY,
                name TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS memberships (
                user_id TEXT NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
                workspace_id TEXT NOT NULL REFERENCES workspaces(workspace_id) ON DELETE CASCADE,
                role TEXT NOT NULL DEFAULT 'viewer',
                PRIMARY KEY (user_id, workspace_id)
            );
            CREATE TABLE IF NOT EXISTS favorites (
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                tool_id TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                tags TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                PRIMARY KEY (user_id, workspace_id, tool_id)
            );
            CREATE TABLE IF NOT EXISTS saved_tasks (
                saved_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                task_id TEXT NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE (user_id, workspace_id, task_id)
            );
            CREATE TABLE IF NOT EXISTS workflows (
                workflow_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                task TEXT NOT NULL,
                document_id TEXT,
                plan_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS shares (
                token TEXT PRIMARY KEY,
                task_id TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS settings (
                user_id TEXT PRIMARY KEY,
                theme TEXT NOT NULL DEFAULT 'dark',
                offline_mode INTEGER NOT NULL DEFAULT 1,
                notifications INTEGER NOT NULL DEFAULT 1,
                email_notifications INTEGER NOT NULL DEFAULT 0,
                high_contrast INTEGER NOT NULL DEFAULT 0,
                workspace_id TEXT NOT NULL DEFAULT 'ws_demo',
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                action TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS task_feedback (
                task_id TEXT NOT NULL,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                useful INTEGER NOT NULL CHECK (useful IN (0, 1)),
                created_at TEXT NOT NULL,
                PRIMARY KEY (task_id, user_id)
            );
            CREATE TABLE IF NOT EXISTS notifications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                title TEXT NOT NULL,
                body TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'info',
                read_at TEXT,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS feature_flags (
                name TEXT PRIMARY KEY,
                enabled INTEGER NOT NULL DEFAULT 1,
                description TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS webhooks (
                webhook_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                url TEXT NOT NULL,
                event TEXT NOT NULL DEFAULT 'task.completed',
                secret TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS scheduled_runs (
                schedule_id TEXT PRIMARY KEY,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                task TEXT NOT NULL,
                cadence TEXT NOT NULL DEFAULT 'daily',
                next_run_at TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                workflow_id TEXT NOT NULL DEFAULT '',
                last_run_at TEXT NOT NULL DEFAULT '',
                last_status TEXT NOT NULL DEFAULT '',
                last_result_id TEXT NOT NULL DEFAULT '',
                last_error TEXT NOT NULL DEFAULT '',
                trigger_secret TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS provider_overrides (
                tool_id TEXT NOT NULL,
                field_name TEXT NOT NULL,
                value TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (tool_id, field_name)
            );
            CREATE TABLE IF NOT EXISTS api_keys (
                user_id TEXT NOT NULL,
                provider TEXT NOT NULL,
                ciphertext TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                PRIMARY KEY (user_id, provider)
            );
            CREATE TABLE IF NOT EXISTS workspace_tools (
                tool_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                operation_tool_id TEXT NOT NULL,
                default_params_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS api_specs (
                spec_id TEXT PRIMARY KEY,
                workspace_id TEXT NOT NULL,
                owner_user_id TEXT NOT NULL,
                source TEXT NOT NULL,
                source_ref TEXT NOT NULL,
                spec_url TEXT NOT NULL,
                title TEXT NOT NULL,
                api_version TEXT NOT NULL DEFAULT '',
                description TEXT NOT NULL DEFAULT '',
                servers_json TEXT NOT NULL DEFAULT '[]',
                security_json TEXT NOT NULL DEFAULT '{}',
                operations_json TEXT NOT NULL DEFAULT '[]',
                state TEXT NOT NULL DEFAULT 'imported',
                validation_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(workspace_id, source, source_ref)
            );
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                applied_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS agents (
                agent_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                summary TEXT NOT NULL,
                category TEXT NOT NULL DEFAULT 'custom',
                visibility TEXT NOT NULL DEFAULT 'private',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS agent_versions (
                version_id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
                version INTEGER NOT NULL,
                instructions TEXT NOT NULL,
                capabilities_json TEXT NOT NULL DEFAULT '[]',
                input_schema_json TEXT NOT NULL DEFAULT '{}',
                output_schema_json TEXT NOT NULL DEFAULT '{}',
                permissions_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL,
                UNIQUE(agent_id, version)
            );
            CREATE TABLE IF NOT EXISTS agent_installations (
                installation_id TEXT PRIMARY KEY,
                agent_id TEXT NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
                version_id TEXT NOT NULL REFERENCES agent_versions(version_id),
                workspace_id TEXT NOT NULL,
                installed_by TEXT NOT NULL,
                config_json TEXT NOT NULL DEFAULT '{}',
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE(workspace_id, agent_id)
            );
            CREATE TABLE IF NOT EXISTS knowledge_collections (
                collection_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                document_ids_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS external_agents (
                endpoint_url TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                provider TEXT NOT NULL DEFAULT '',
                version TEXT NOT NULL DEFAULT '',
                protocol_version TEXT NOT NULL DEFAULT '',
                skills_json TEXT NOT NULL DEFAULT '[]',
                capabilities_json TEXT NOT NULL DEFAULT '[]',
                verification TEXT NOT NULL DEFAULT 'unverified',
                verification_json TEXT NOT NULL DEFAULT '{}',
                card_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                verified_at TEXT,
                rpc_url TEXT NOT NULL DEFAULT ''
            );
            CREATE TABLE IF NOT EXISTS skills (
                skill_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                slug TEXT NOT NULL,
                summary TEXT NOT NULL DEFAULT '',
                category TEXT NOT NULL DEFAULT 'custom',
                tags_json TEXT NOT NULL DEFAULT '[]',
                visibility TEXT NOT NULL DEFAULT 'private',
                version TEXT NOT NULL DEFAULT '1.0.0',
                instructions TEXT NOT NULL DEFAULT '',
                capabilities_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(workspace_id, slug)
            );
            CREATE TABLE IF NOT EXISTS skill_versions (
                version_id TEXT PRIMARY KEY,
                skill_id TEXT NOT NULL REFERENCES skills(skill_id) ON DELETE CASCADE,
                version TEXT NOT NULL,
                instructions TEXT NOT NULL,
                capabilities_json TEXT NOT NULL DEFAULT '[]',
                summary TEXT NOT NULL DEFAULT '',
                readme TEXT NOT NULL DEFAULT '',
                changelog TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'published',
                created_at TEXT NOT NULL,
                UNIQUE(skill_id, version)
            );
            CREATE TABLE IF NOT EXISTS skill_installations (
                installation_id TEXT PRIMARY KEY,
                skill_id TEXT NOT NULL REFERENCES skills(skill_id) ON DELETE CASCADE,
                version TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                installed_by TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL,
                UNIQUE(workspace_id, skill_id)
            );
            CREATE TABLE IF NOT EXISTS agent_skill_bindings (
                agent_id TEXT NOT NULL REFERENCES agents(agent_id) ON DELETE CASCADE,
                skill_id TEXT NOT NULL REFERENCES skills(skill_id) ON DELETE CASCADE,
                version TEXT NOT NULL,
                user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                PRIMARY KEY (agent_id, skill_id)
            );
            CREATE TABLE IF NOT EXISTS teams (
                team_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                coordinator_agent_id TEXT NOT NULL DEFAULT '',
                members_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS evaluation_runs (
                run_id TEXT PRIMARY KEY,
                suite TEXT NOT NULL,
                mode TEXT NOT NULL DEFAULT 'agent',
                agent_id TEXT NOT NULL DEFAULT '',
                version_id TEXT NOT NULL DEFAULT '',
                workspace_id TEXT NOT NULL DEFAULT '',
                triggered_by TEXT NOT NULL DEFAULT '',
                status TEXT NOT NULL DEFAULT 'completed',
                metrics_json TEXT NOT NULL DEFAULT '{}',
                detail_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workflow_definitions (
                workflow_id TEXT PRIMARY KEY,
                owner_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                name TEXT NOT NULL,
                visibility TEXT NOT NULL DEFAULT 'private',
                category TEXT NOT NULL DEFAULT 'custom',
                tags_json TEXT NOT NULL DEFAULT '[]',
                source_workflow_id TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS workflow_versions (
                version_id TEXT PRIMARY KEY,
                workflow_id TEXT NOT NULL REFERENCES workflow_definitions(workflow_id) ON DELETE CASCADE,
                version INTEGER NOT NULL,
                graph_json TEXT NOT NULL,
                created_at TEXT NOT NULL,
                UNIQUE(workflow_id, version)
            );
            CREATE TABLE IF NOT EXISTS workflow_runs (
                workflow_run_id TEXT PRIMARY KEY,
                workflow_id TEXT NOT NULL REFERENCES workflow_definitions(workflow_id),
                version_id TEXT NOT NULL REFERENCES workflow_versions(version_id),
                actor_user_id TEXT NOT NULL,
                workspace_id TEXT NOT NULL,
                status TEXT NOT NULL,
                input_text TEXT NOT NULL,
                result_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                finished_at TEXT,
                checkpoint_json TEXT NOT NULL DEFAULT '{}',
                pause_requested INTEGER NOT NULL DEFAULT 0
            );
            CREATE INDEX IF NOT EXISTS idx_agents_workspace ON agents(workspace_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_external_agents_workspace ON external_agents(workspace_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_agent_versions_agent ON agent_versions(agent_id, version DESC);
            CREATE INDEX IF NOT EXISTS idx_installations_workspace
                ON agent_installations(workspace_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_workflow_runs_workspace ON workflow_runs(workspace_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_skills_workspace ON skills(workspace_id, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_skills_public ON skills(visibility, updated_at DESC);
            CREATE INDEX IF NOT EXISTS idx_skill_installations_workspace
                ON skill_installations(workspace_id, created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at DESC);
            CREATE INDEX IF NOT EXISTS idx_notifications_user ON notifications(user_id, created_at DESC);
            """
        )
        self._connection.commit()
        try:
            self._connection.execute("ALTER TABLE webhooks ADD COLUMN secret TEXT NOT NULL DEFAULT ''")
            self._connection.commit()
        except Exception:
            pass
        try:
            self._connection.execute("ALTER TABLE external_agents ADD COLUMN rpc_url TEXT NOT NULL DEFAULT ''")
            self._connection.commit()
        except Exception:
            pass
        for _migration in (
            "ALTER TABLE workflow_runs ADD COLUMN checkpoint_json TEXT NOT NULL DEFAULT '{}'",
            "ALTER TABLE workflow_runs ADD COLUMN pause_requested INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE scheduled_runs ADD COLUMN workflow_id TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE scheduled_runs ADD COLUMN last_run_at TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE scheduled_runs ADD COLUMN last_status TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE scheduled_runs ADD COLUMN last_result_id TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE scheduled_runs ADD COLUMN last_error TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE scheduled_runs ADD COLUMN trigger_secret TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE workflow_definitions ADD COLUMN visibility TEXT NOT NULL DEFAULT 'private'",
            "ALTER TABLE workflow_definitions ADD COLUMN category TEXT NOT NULL DEFAULT 'custom'",
            "ALTER TABLE workflow_definitions ADD COLUMN tags_json TEXT NOT NULL DEFAULT '[]'",
            "ALTER TABLE workflow_definitions ADD COLUMN source_workflow_id TEXT NOT NULL DEFAULT ''",
        ):
            try:
                self._connection.execute(_migration)
                self._connection.commit()
            except Exception:
                pass
        try:
            self._connection.execute("ALTER TABLE agents ADD COLUMN archived_at TEXT")
            self._connection.commit()
        except Exception:
            pass
        columns = {
            str(row["name"])
            for row in self._connection.execute("PRAGMA table_info(settings)").fetchall()
        }
        if "email_notifications" not in columns:
            self._connection.execute(
                "ALTER TABLE settings ADD COLUMN email_notifications INTEGER NOT NULL DEFAULT 0"
            )
            self._connection.commit()
        self._ensure_demo()
        self._seed_flags()
        self._seed_marketplace_agents()
        self._align_seeded_agent_capabilities()
        self._align_coordinator_capabilities()
        self._record_schema_version(2)

    def _secret(self) -> bytes:
        row = self._connection.execute("SELECT value FROM platform_meta WHERE key = 'secret'").fetchone()
        if row:
            return unb64(row["value"])
        value = secrets.token_bytes(32)
        self._connection.execute("INSERT INTO platform_meta (key, value) VALUES ('secret', ?)", (b64(value),))
        self._connection.commit()
        return value

    def _ensure_demo(self) -> None:
        now = iso()
        with self._lock:
            self._connection.execute(
                """
                INSERT OR IGNORE INTO users
                    (user_id, email, display_name, password_hash, is_admin, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (DEMO_USER_ID, "demo@agentbazaar.local", "Demo explorer", "", now),
            )
            self._connection.execute(
                "INSERT OR IGNORE INTO workspaces (workspace_id, name, created_at) VALUES (?, ?, ?)",
                (DEMO_WORKSPACE_ID, "AgentBazaar", now),
            )
            # Replace the legacy demo placeholder on existing local databases.
            self._connection.execute(
                "UPDATE workspaces SET name = 'AgentBazaar' WHERE workspace_id = ? AND name = 'Acme Engineering'",
                (DEMO_WORKSPACE_ID,),
            )
            self._connection.execute(
                """
                INSERT OR IGNORE INTO memberships (user_id, workspace_id, role)
                VALUES (?, ?, 'admin')
                """,
                (DEMO_USER_ID, DEMO_WORKSPACE_ID),
            )
            self._connection.execute(
                """
                INSERT OR IGNORE INTO settings
                    (user_id, theme, offline_mode, notifications, high_contrast, workspace_id, updated_at)
                VALUES (?, 'dark', 1, 1, 0, ?, ?)
                """,
                (DEMO_USER_ID, DEMO_WORKSPACE_ID, now),
            )
            self._connection.execute(
                """
                INSERT INTO notifications (user_id, workspace_id, title, body, kind, created_at)
                SELECT ?, ?, ?, ?, 'info', ?
                WHERE NOT EXISTS (SELECT 1 FROM notifications WHERE user_id = ?)
                """,
                (
                    DEMO_USER_ID,
                    DEMO_WORKSPACE_ID,
                    "Welcome to Agent Bazaar",
                    "Start with a starter question, then save the runs you want to keep.",
                    now,
                    DEMO_USER_ID,
                ),
            )
            self._connection.commit()

    def _seed_flags(self) -> None:
        flags = {
            "marketplace": ("Search and inspect the tool catalogue.", 1),
            "sharing": ("Create read-only share links for task results.", 1),
            "analytics": ("Show usage and provider health dashboards.", 1),
            "webhooks": ("Send completion events to registered webhooks.", 1),
            "scheduled_runs": ("Allow saved tasks to be scheduled.", 0),
            "high_contrast": ("Offer the high-contrast theme.", 1),
        }
        with self._lock:
            for name, (description, enabled) in flags.items():
                self._connection.execute(
                    """
                    INSERT OR IGNORE INTO feature_flags (name, enabled, description)
                    VALUES (?, ?, ?)
                    """,
                    (name, enabled, description),
                )
            self._connection.commit()

    def _record_schema_version(self, version: int) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT OR IGNORE INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                (version, iso()),
            )
            self._connection.commit()

    # Curated catalogue definitions. Each agent bundles real catalogue tools
    # (verified tool ids) and executes through the standard installed-agent
    # runtime; tools themselves are never presented as agents. Summaries
    # avoid slot-shadowing phrasing (see _align_seeded_agent_capabilities).
    _CATALOGUE_AGENTS = [
        (
            "agent_weather_guide", "av_weather_guide_1", "Local Weather Guide",
            ALIGNED_WEATHER_SUMMARY, "research",
            "Use the provided forecast service. Summarize the conditions, temperature, and useful "
            "precautions. State when forecast data is unavailable.",
            ["open-meteo-forecast", "nominatim-geocode"],
        ),
        (
            "agent_research_librarian", "av_research_librarian_1", "Research Librarian",
            "Searches scholarly sources and reference works, then synthesizes findings with citations to the underlying records.",
            "research",
            "Search academic indexes first, cross-check claims across sources, and report titles, authors and years from the returned records. Say when a source returned nothing.",
            ["arxiv-search", "semanticscholar-search", "openalex-search", "crossref-works", "wikipedia-summary", "wikidata-search"],
        ),
        (
            "agent_news_analyst", "av_news_analyst_1", "News & Public Events Analyst",
            "Monitors news feeds and public event streams, summarizing what is happening and what changed recently.",
            "news",
            "Use the news and event tools, group findings by recency, and distinguish confirmed reports from single-source items. State when feeds returned no items.",
            ["hackernews-search", "rss-feed", "nasa-eonet-events", "usgs-earthquakes"],
        ),
        (
            "agent_document_intelligence", "av_document_intelligence_1", "Document Intelligence",
            "Answers questions grounded in documents uploaded to the workspace, quoting the relevant passage.",
            "documents",
            "Answer only from the selected knowledge sources. Quote or paraphrase the supporting passage and say plainly when the documents do not contain the answer.",
            ["document-qa"],
        ),
        (
            "agent_data_analyst", "av_data_analyst_1", "Data Analyst",
            "Queries structured data sources and transforms results into clear comparisons, trends and summaries.",
            "data-analytics",
            "Use the structured-data tools to retrieve records, transform them when needed, and present results with the underlying numbers. Never invent figures that were not returned.",
            ["university-sql", "data-transform"],
        ),
        (
            "agent_markets_intelligence", "av_markets_intelligence_1", "Business & Markets Intelligence",
            "Reports market prices, exchange rates and country indicators with timestamps and source attribution.",
            "business-intelligence",
            "Fetch live values with the finance and currency tools, state the source and retrieval time, and avoid presenting stale or mock values as live.",
            ["yahoo-finance-quote", "coingecko-price", "frankfurter-currency", "exchangerate-latest", "worldbank-indicator", "restcountries-facts"],
        ),
        (
            "agent_developer_assistant", "av_developer_assistant_1", "Developer Research Assistant",
            "Searches public code repositories and developer Q&A to find relevant projects, examples and answers.",
            "coding",
            "Search repositories and questions, summarize relevance with links, and note license or maintenance signals when returned. Do not claim to have run code you only found.",
            ["github-search", "stackexchange-search"],
        ),
        (
            "agent_language_assistant", "av_language_assistant_1", "Translation & Language Assistant",
            "Translates text between languages, checks grammar, explains word meanings, and keeps tone consistent with the source.",
            "communication",
            "Translate faithfully using the translation tools, flag ambiguous phrases, and use the grammar checker when asked to proofread. Show the original text alongside the result.",
            ["mymemory-translate", "libretranslate-translate", "languagetool-check", "dictionary-define"],
        ),
        (
            "agent_location_guide", "av_location_guide_1", "Location & Travel Guide",
            "Resolves place names to coordinates and assembles practical location and travel context.",
            "specialized",
            "Geocode places accurately, enrich with country and travel-guide context, and present coordinates with the resolved place name. State when a place could not be resolved.",
            ["nominatim-geocode", "geonames-search", "wikivoyage-guide", "restcountries-facts"],
        ),
        (
            "agent_knowledge_reference", "av_knowledge_reference_1", "Knowledge & Reference",
            "Looks up books, encyclopedic summaries and reference entries, and answers factual questions with sources.",
            "knowledge",
            "Search book and reference sources, summarize with attribution, and say when sources disagree or nothing was found.",
            ["open-library-search", "google-books-search", "dbpedia-summary", "wikipedia-summary"],
        ),
        (
            "agent_productivity_tools", "av_productivity_tools_1", "Productivity Utilities",
            "Performs small deterministic utilities: transforming data, generating identifiers and QR codes, shortening links, and checking password strength.",
            "productivity",
            "Use the utility tools exactly as requested and report their raw outputs. Never expose or invent secrets; password checks must only report strength, not store the password.",
            ["data-transform", "qrcode-generate", "uuid-generate", "password-tools", "isgd-shorten", "email-validate"],
        ),
        (
            "agent_research_agent", "av_research_agent_1", "Research Agent",
            "Conducts focused research across academic, encyclopedic and developer sources.",
            "research",
            "Decompose the request into source-specific searches, cite returned records, and distinguish findings from unsupported inference.",
            ["arxiv-search", "semanticscholar-search", "openalex-search", "crossref-works", "wikipedia-summary", "wikidata-search"],
        ),
        (
            "agent_data_analyst_agent", "av_data_analyst_agent_1", "Data Analyst Agent",
            "Queries structured data and transforms returned records into clear analytical summaries.",
            "data-analytics",
            "Use university-sql for structured questions and data-transform for deterministic transformations; never invent values absent from provider output.",
            ["university-sql", "data-transform"],
        ),
        (
            "agent_api_integration", "av_api_integration_1", "API Integration Agent",
            "Inspects and exercises existing API-backed tools for developer and integration workflows.",
            "integrations",
            "Use only the listed real provider tools, pass typed parameters explicitly, and report API results or concrete errors without fabricating responses.",
            ["github-search", "stackexchange-search", "rss-feed", "email-validate", "data-transform"],
        ),
        (
            "agent_document_intelligence_new", "av_document_intelligence_new_1", "Document Intelligence Agent",
            "Answers questions only from selected workspace documents with extractive citations.",
            "documents",
            "Use document-qa for every document question, scope retrieval to selected document IDs, and state when the selected sources do not contain the answer.",
            ["document-qa"],
        ),
        (
            "agent_workflow_coordinator", "av_workflow_coordinator_1", "Workflow Coordinator Agent",
            "Coordinates document, research, data and communication handoffs between real specialist tools.",
            "orchestration",
            "Break a multi-step request into capability-specific sub-goals, hand outputs to the next step, and preserve task and handoff evidence.",
            [
                "document-qa",
                "arxiv-search",
                "crossref-works",
                "openalex-search",
                "semanticscholar-search",
                "github-search",
                "hackernews-search",
                "university-sql",
                "data-transform",
                "uuid-generate",
            ],
        ),
    ]

    def _seed_marketplace_agents(self) -> None:
        with self._lock:
            now = iso()
            for agent_id, version_id, name, summary, category, instructions, capabilities in self._CATALOGUE_AGENTS:
                existing = self._connection.execute(
                    "SELECT 1 FROM agents WHERE agent_id = ?", (agent_id,)
                ).fetchone()
                if existing:
                    continue
                self._connection.execute(
                    "INSERT INTO agents(agent_id, owner_user_id, workspace_id, name, summary, category, visibility, "
                    "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, 'public', ?, ?)",
                    (agent_id, DEMO_USER_ID, DEMO_WORKSPACE_ID, name, summary, category, now, now),
                )
                self._connection.execute(
                    "INSERT INTO agent_versions(version_id, agent_id, version, instructions, capabilities_json, "
                    "status, created_at) VALUES (?, ?, 1, ?, ?, 'published', ?)",
                    (version_id, agent_id, instructions, json.dumps(capabilities), now),
                )
            self._connection.commit()

    def _align_seeded_agent_capabilities(self) -> None:
        """Align the seeded weather agent with what its runs actually need.

        The planner resolves a place before forecasting, so the geocoder must
        be inside the agent's allowed services or every run fails with
        "No eligible tool for GeocodeLocation". The agent summary must also
        avoid the ``forecast for <place>`` phrasing: the run prompt decomposes
        purpose + request together and the first location match wins, so a
        purpose like "a forecast for a place" used to shadow the user's real
        location. Databases seeded before this release carry both problems;
        fix them once. Idempotent: it only ever adds the geocoder and
        rewrites the summary when it still has the old wording.
        """
        with self._lock:
            self._connection.execute(
                "UPDATE agents SET summary = ? "
                "WHERE agent_id = 'agent_weather_guide' "
                "AND summary = 'Get a current forecast for a place and receive a short, practical explanation.'",
                (ALIGNED_WEATHER_SUMMARY,),
            )
            row = self._connection.execute(
                "SELECT version_id, capabilities_json FROM agent_versions "
                "WHERE agent_id = 'agent_weather_guide' AND status = 'published'"
            ).fetchone()
            if not row:
                self._connection.commit()
                return
            try:
                capabilities = json.loads(row["capabilities_json"] or "[]")
            except ValueError:
                self._connection.commit()
                return
            if isinstance(capabilities, list) and "open-meteo-forecast" in capabilities:
                if "nominatim-geocode" not in capabilities:
                    capabilities.append("nominatim-geocode")
                    self._connection.execute(
                        "UPDATE agent_versions SET capabilities_json = ? WHERE version_id = ?",
                        (json.dumps(capabilities), row["version_id"]),
                    )
            self._connection.commit()

    def _align_coordinator_capabilities(self) -> None:
        """Give the seeded coordinator every real research source it advertises.

        Its published version originally allowed only arXiv. When the trust
        registry demoted arXiv, a coordinator research request had no eligible
        candidate even though three other keyless research providers were
        registered. Only the seeded version is touched, and only to add tools.
        """
        aligned = [
            "crossref-works",
            "openalex-search",
            "semanticscholar-search",
        ]
        with self._lock:
            row = self._connection.execute(
                "SELECT version_id, capabilities_json FROM agent_versions "
                "WHERE agent_id = 'agent_workflow_coordinator' AND status = 'published'"
            ).fetchone()
            if not row:
                return
            try:
                capabilities = json.loads(row["capabilities_json"] or "[]")
            except ValueError:
                return
            if not isinstance(capabilities, list):
                return
            missing = [tool_id for tool_id in aligned if tool_id not in capabilities]
            if missing:
                capabilities.extend(missing)
                self._connection.execute(
                    "UPDATE agent_versions SET capabilities_json = ? WHERE version_id = ?",
                    (json.dumps(capabilities), row["version_id"]),
                )
            self._connection.commit()

    @staticmethod
    def _agent_row(row: Any) -> dict[str, Any]:
        item = dict(row)
        for field in (
            "capabilities_json",
            "input_schema_json",
            "output_schema_json",
            "permissions_json",
            "config_json",
        ):
            if field in item:
                try:
                    item[field.removesuffix("_json")] = json.loads(item[field])
                except (TypeError, json.JSONDecodeError):
                    item[field.removesuffix("_json")] = [] if field == "capabilities_json" else {}
                item.pop(field, None)
        return item

    def create_agent(
        self, user_id: str, workspace_id: str, name: str, summary: str, instructions: str,
        capabilities: list[str], category: str = "custom", visibility: str = "private",
    ) -> dict[str, Any]:
        clean_name, clean_summary = name.strip(), summary.strip()
        clean_instructions = instructions.strip()
        if not clean_name or not clean_summary or not clean_instructions:
            raise ValueError("Name, purpose, and instructions are required.")
        if visibility not in {"private", "public"}:
            raise ValueError("Visibility must be private or public.")
        tool_ids = list(dict.fromkeys(str(value).strip() for value in capabilities if str(value).strip()))
        if len(tool_ids) > 30:
            raise ValueError("An agent can declare at most 30 capabilities.")
        agent_id, version_id, now = f"agent_{secrets.token_hex(8)}", f"av_{secrets.token_hex(8)}", iso()
        with self._lock:
            self._connection.execute(
                "INSERT INTO agents(agent_id, owner_user_id, workspace_id, name, summary, category, visibility, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    agent_id,
                    user_id,
                    workspace_id,
                    clean_name,
                    clean_summary,
                    category.strip() or "custom",
                    visibility,
                    now,
                    now,
                ),
            )
            self._connection.execute(
                "INSERT INTO agent_versions(version_id, agent_id, version, instructions, capabilities_json, "
                "created_at) VALUES (?, ?, 1, ?, ?, ?)",
                (version_id, agent_id, clean_instructions, json.dumps(tool_ids), now),
            )
            self._connection.commit()
        return self.agent(agent_id, user_id, workspace_id) or {}

    def agent(
        self, agent_id: str, user_id: str | None = None, workspace_id: str | None = None, public_only: bool = False, include_archived: bool = False
    ) -> dict[str, Any] | None:
        query = """SELECT a.agent_id, a.owner_user_id, a.workspace_id, a.name, a.summary, a.category, a.visibility,
                          a.created_at, a.updated_at, a.archived_at, v.version_id, v.version, v.instructions, v.capabilities_json,
                          v.input_schema_json, v.output_schema_json, v.permissions_json, v.status AS version_status
                   FROM agents a JOIN agent_versions v ON v.agent_id = a.agent_id
                   WHERE a.agent_id = ? AND v.version = (SELECT MAX(v2.version)
                       FROM agent_versions v2 WHERE v2.agent_id = a.agent_id)""" + ("" if include_archived else " AND a.archived_at IS NULL")
        params: list[Any] = [agent_id]
        if user_id and workspace_id:
            query += (
                " AND ((a.owner_user_id = ? AND a.workspace_id = ?) "
                "OR (a.visibility = 'public' AND v.status = 'published'))"
            )
            params += [user_id, workspace_id]
        elif public_only:
            query += " AND a.visibility = 'public' AND v.status = 'published'"
        else:
            return None
        with self._lock:
            row = self._connection.execute(query, params).fetchone()
        return self._agent_row(row) if row else None

    def list_agents(
        self, user_id: str | None = None, workspace_id: str | None = None, public_only: bool = False, include_archived: bool = False
    ) -> list[dict[str, Any]]:
        query = """SELECT a.agent_id, a.owner_user_id, a.workspace_id, a.name, a.summary, a.category, a.visibility,
                          a.created_at, a.updated_at, a.archived_at, v.version_id, v.version, v.instructions, v.capabilities_json,
                          v.input_schema_json, v.output_schema_json, v.permissions_json, v.status AS version_status
                   FROM agents a JOIN agent_versions v ON v.agent_id = a.agent_id
                   WHERE v.version = (SELECT MAX(v2.version) FROM agent_versions v2 WHERE v2.agent_id = a.agent_id)""" + ("" if include_archived else " AND a.archived_at IS NULL")
        params: list[Any] = []
        if user_id and workspace_id:
            query += (
                " AND ((a.owner_user_id = ? AND a.workspace_id = ?) "
                "OR (a.visibility = 'public' AND v.status = 'published'))"
            )
            params.extend([user_id, workspace_id])
        elif public_only:
            query += " AND a.visibility = 'public' AND v.status = 'published'"
        else:
            return []
        query += " ORDER BY a.updated_at DESC"
        with self._lock:
            rows = self._connection.execute(query, params).fetchall()
        return [self._agent_row(row) for row in rows]

    def publish_agent(self, agent_id: str, user_id: str, workspace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT v.version_id FROM agents a JOIN agent_versions v ON v.agent_id = a.agent_id "
                "WHERE a.agent_id = ? AND a.owner_user_id = ? AND a.workspace_id = ? "
                "AND v.version = (SELECT MAX(v2.version) FROM agent_versions v2 WHERE v2.agent_id = a.agent_id) "
                "AND v.status = 'draft'",
                (agent_id, user_id, workspace_id),
            ).fetchone()
            if not row:
                return None
            self._connection.execute(
                "UPDATE agent_versions SET status = 'published' WHERE version_id = ?", (row["version_id"],)
            )
            self._connection.commit()
        return self.agent(agent_id, user_id, workspace_id)

    def install_agent(self, agent_id: str, version_id: str, user_id: str, workspace_id: str) -> dict[str, Any] | None:
        installation_id, now = f"inst_{secrets.token_hex(8)}", iso()
        with self._lock:
            version = self._connection.execute(
                "SELECT a.visibility, a.owner_user_id, a.workspace_id, v.status "
                "FROM agents a JOIN agent_versions v ON v.agent_id = a.agent_id "
                "WHERE a.agent_id = ? AND v.version_id = ? "
                "AND (a.visibility = 'public' OR (a.owner_user_id = ? AND a.workspace_id = ?))",
                (agent_id, version_id, user_id, workspace_id),
            ).fetchone()
            if not version or version["status"] != "published":
                return None
            self._connection.execute(
                "INSERT INTO agent_installations(installation_id, agent_id, version_id, workspace_id, "
                "installed_by, created_at) VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(workspace_id, agent_id) DO UPDATE SET "
                "version_id=excluded.version_id, installed_by=excluded.installed_by, enabled=1",
                (installation_id, agent_id, version_id, workspace_id, user_id, now),
            )
            self._connection.commit()
            row = self._connection.execute(
                "SELECT i.installation_id, i.agent_id, i.version_id, i.workspace_id, i.installed_by, "
                "i.config_json, i.enabled, i.created_at, a.name, a.summary "
                "FROM agent_installations i JOIN agents a ON a.agent_id = i.agent_id "
                "WHERE i.workspace_id = ? AND i.agent_id = ?",
                (workspace_id, agent_id),
            ).fetchone()
        return self._agent_row(row) if row else None

    def installations(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT i.installation_id, i.agent_id, i.version_id, i.workspace_id, i.installed_by, "
                "i.config_json, i.enabled, i.created_at, a.name, a.summary "
                "FROM agent_installations i JOIN agents a ON a.agent_id = i.agent_id "
                "WHERE i.workspace_id = ? ORDER BY i.created_at DESC",
                (workspace_id,),
            ).fetchall()
        return [self._agent_row(row) for row in rows]

    def installation(self, installation_id: str, workspace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT i.installation_id, i.agent_id, i.version_id, i.workspace_id, i.installed_by, "
                "i.config_json, i.enabled, i.created_at, a.name, a.summary, v.instructions, v.capabilities_json "
                "FROM agent_installations i JOIN agents a ON a.agent_id = i.agent_id "
                "JOIN agent_versions v ON v.version_id = i.version_id "
                "WHERE i.installation_id = ? AND i.workspace_id = ?",
                (installation_id, workspace_id),
            ).fetchone()
        return self._agent_row(row) if row else None

    def set_installation_enabled(self, installation_id: str, workspace_id: str, enabled: bool) -> bool:
        with self._lock:
            result = self._connection.execute(
                "UPDATE agent_installations SET enabled = ? WHERE installation_id = ? AND workspace_id = ?",
                (int(enabled), installation_id, workspace_id),
            )
            self._connection.commit()
        return result.rowcount > 0

    def update_agent(
        self, agent_id: str, user_id: str, workspace_id: str, *,
        name: str | None = None, summary: str | None = None, category: str | None = None,
        visibility: str | None = None, instructions: str | None = None,
        capabilities: list[str] | None = None,
    ) -> dict[str, Any] | None:
        """Update owner-editable metadata; instruction/capability changes create a new draft version."""
        with self._lock:
            row = self._connection.execute(
                "SELECT a.name, a.summary, a.category, a.visibility, v.version, v.instructions, "
                "v.capabilities_json, v.input_schema_json, v.output_schema_json, v.permissions_json "
                "FROM agents a JOIN agent_versions v ON v.agent_id = a.agent_id "
                "WHERE a.agent_id = ? AND a.owner_user_id = ? AND a.workspace_id = ? AND a.archived_at IS NULL "
                "AND v.version = (SELECT MAX(v2.version) FROM agent_versions v2 WHERE v2.agent_id = a.agent_id)",
                (agent_id, user_id, workspace_id),
            ).fetchone()
            if not row:
                return None
            updates: dict[str, str] = {}
            if name is not None:
                if not name.strip():
                    raise ValueError("Name is required.")
                updates["name"] = name.strip()
            if summary is not None:
                if not summary.strip():
                    raise ValueError("Purpose is required.")
                updates["summary"] = summary.strip()
            if category is not None:
                updates["category"] = category.strip() or "custom"
            if visibility is not None:
                if visibility not in {"private", "public"}:
                    raise ValueError("Visibility must be private or public.")
                updates["visibility"] = visibility
            now = iso()
            if updates:
                updates["updated_at"] = now
                assignments = ", ".join(f"{key} = ?" for key in updates)
                self._connection.execute(
                    f"UPDATE agents SET {assignments} WHERE agent_id = ? AND owner_user_id = ? AND workspace_id = ?",
                    (*updates.values(), agent_id, user_id, workspace_id),
                )
            tool_ids: list[str] | None = None
            if capabilities is not None:
                tool_ids = list(dict.fromkeys(str(value).strip() for value in capabilities if str(value).strip()))
                if len(tool_ids) > 30:
                    raise ValueError("An agent can declare at most 30 capabilities.")
            new_instructions = row["instructions"]
            if instructions is not None:
                if not instructions.strip():
                    raise ValueError("Instructions are required.")
                new_instructions = instructions.strip()
            current_caps = json.loads(row["capabilities_json"] or "[]")
            caps_changed = tool_ids is not None and tool_ids != current_caps
            if new_instructions != row["instructions"] or caps_changed:
                self._connection.execute(
                    "INSERT INTO agent_versions(version_id, agent_id, version, instructions, capabilities_json, "
                    "input_schema_json, output_schema_json, permissions_json, status, created_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)",
                    (
                        f"av_{secrets.token_hex(8)}", agent_id, int(row["version"]) + 1, new_instructions,
                        json.dumps(tool_ids if tool_ids is not None else current_caps),
                        row["input_schema_json"], row["output_schema_json"], row["permissions_json"], now,
                    ),
                )
                self._connection.execute(
                    "UPDATE agents SET updated_at = ? WHERE agent_id = ?", (now, agent_id)
                )
            self._connection.commit()
        return self.agent(agent_id, user_id, workspace_id)

    def archive_agent(self, agent_id: str, user_id: str, workspace_id: str) -> bool:
        """Soft-delete: hide from listings and disable installations; history is preserved."""
        with self._lock:
            cursor = self._connection.execute(
                "UPDATE agents SET archived_at = ?, updated_at = ? WHERE agent_id = ? "
                "AND owner_user_id = ? AND workspace_id = ? AND archived_at IS NULL",
                (iso(), iso(), agent_id, user_id, workspace_id),
            )
            if cursor.rowcount:
                self._connection.execute(
                    "UPDATE agent_installations SET enabled = 0 WHERE agent_id = ? AND workspace_id = ?",
                    (agent_id, workspace_id),
                )
            self._connection.commit()
        return cursor.rowcount > 0

    def restore_agent(self, agent_id: str, user_id: str, workspace_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "UPDATE agents SET archived_at = NULL, updated_at = ? WHERE agent_id = ? "
                "AND owner_user_id = ? AND workspace_id = ? AND archived_at IS NOT NULL",
                (iso(), agent_id, user_id, workspace_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    # -- agent versions / teams / evaluations (Phase 4/5/6) -------------------

    def agent_versions(self, agent_id: str, user_id: str, workspace_id: str) -> list[dict[str, Any]] | None:
        """All versions for the owner; published-only for other workspace viewers."""
        with self._lock:
            agent = self._connection.execute(
                "SELECT owner_user_id, workspace_id, visibility FROM agents WHERE agent_id = ? AND archived_at IS NULL",
                (agent_id,),
            ).fetchone()
            if not agent:
                return None
            is_owner = agent["owner_user_id"] == user_id and agent["workspace_id"] == workspace_id
            is_installed = self._connection.execute(
                "SELECT 1 FROM agent_installations WHERE agent_id = ? AND workspace_id = ?",
                (agent_id, workspace_id),
            ).fetchone() is not None
            if not is_owner and agent["visibility"] != "public" and not is_installed:
                return None
            if is_owner:
                rows = self._connection.execute(
                    "SELECT * FROM agent_versions WHERE agent_id = ? ORDER BY version DESC", (agent_id,)
                ).fetchall()
            else:
                rows = self._connection.execute(
                    "SELECT * FROM agent_versions WHERE agent_id = ? AND status = 'published' ORDER BY version DESC",
                    (agent_id,),
                ).fetchall()
        return [
            {
                "version_id": row["version_id"], "agent_id": agent_id, "version": row["version"],
                "status": row["status"], "instructions": row["instructions"],
                "capabilities": json.loads(row["capabilities_json"] or "[]"),
                "created_at": row["created_at"],
            }
            for row in rows
        ]

    def rollback_agent_version(self, agent_id: str, version_id: str, user_id: str, workspace_id: str) -> dict[str, Any]:
        """Copy a prior version into a NEW draft (never silently replaces production)."""
        with self._lock:
            target = self._connection.execute(
                "SELECT v.* FROM agent_versions v JOIN agents a ON a.agent_id = v.agent_id "
                "WHERE v.agent_id = ? AND v.version_id = ? AND a.owner_user_id = ? AND a.workspace_id = ? "
                "AND a.archived_at IS NULL",
                (agent_id, version_id, user_id, workspace_id),
            ).fetchone()
            if not target:
                raise ValueError("Version not found for this agent.")
            current = self._connection.execute(
                "SELECT MAX(version) AS v FROM agent_versions WHERE agent_id = ?", (agent_id,)
            ).fetchone()
            new_version = int(current["v"] or 0) + 1
            self._connection.execute(
                "INSERT INTO agent_versions(version_id, agent_id, version, instructions, capabilities_json, "
                "input_schema_json, output_schema_json, permissions_json, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'draft', ?)",
                (
                    f"av_{secrets.token_hex(8)}", agent_id, new_version, target["instructions"],
                    target["capabilities_json"], target["input_schema_json"], target["output_schema_json"],
                    target["permissions_json"], iso(),
                ),
            )
            self._connection.execute(
                "UPDATE agents SET updated_at = ? WHERE agent_id = ?", (iso(), agent_id)
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "agent.version_rolled_back", f"{agent_id}:{version_id}")
        return self.agent(agent_id, user_id, workspace_id) or {}

    def create_team(
        self, user_id: str, workspace_id: str, name: str, description: str,
        coordinator_agent_id: str, members: list[dict[str, Any]],
    ) -> dict[str, Any]:
        clean = name.strip()
        if not clean:
            raise ValueError("Give the team a name.")
        if not members or not isinstance(members, list) or len(members) > 12:
            raise ValueError("Add between 1 and 12 team members.")
        with self._lock:
            def _agent_name(agent_id: str) -> str:
                row = self._connection.execute(
                    "SELECT name FROM agents WHERE agent_id = ? AND workspace_id = ? AND archived_at IS NULL",
                    (agent_id, workspace_id),
                ).fetchone()
                if not row:
                    raise ValueError(f"Team member agent not found in this workspace: {agent_id}")
                return str(row["name"])
            coordinator_name = _agent_name(coordinator_agent_id) if coordinator_agent_id else ""
            clean_members: list[dict[str, Any]] = []
            seen: set[str] = set()
            for member in members:
                if not isinstance(member, dict):
                    raise ValueError("Each team member must be an object.")
                agent_id = str(member.get("agent_id") or "").strip()
                capability = str(member.get("capability") or "").strip()
                if not agent_id or not capability:
                    raise ValueError("Each member needs an agent and a capability.")
                if agent_id in seen:
                    continue
                seen.add(agent_id)
                clean_members.append({
                    "agent_id": agent_id, "name": _agent_name(agent_id),
                    "role": str(member.get("role") or capability).strip()[:80],
                    "capability": capability[:80],
                })
            team_id, now = f"team_{secrets.token_hex(8)}", iso()
            self._connection.execute(
                "INSERT INTO teams(team_id, owner_user_id, workspace_id, name, description, "
                "coordinator_agent_id, members_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (team_id, user_id, workspace_id, clean[:120], description.strip()[:500],
                 coordinator_agent_id or "", json.dumps(clean_members), now, now),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "team.created", f"{team_id}:{len(clean_members)} member(s)")
        return self.get_team(team_id, user_id, workspace_id) or {}

    def list_teams(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM teams WHERE owner_user_id = ? AND workspace_id = ? ORDER BY updated_at DESC",
                (user_id, workspace_id),
            ).fetchall()
        return [self._team_row(row) for row in rows]

    def remove_team(self, user_id: str, workspace_id: str, team_id: str) -> bool:
        """Owner-scoped deletion of one team (used by the demo reset script)."""
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM teams WHERE owner_user_id = ? AND workspace_id = ? AND team_id = ?",
                (user_id, workspace_id, team_id),
            )
            self._connection.commit()
        removed = cursor.rowcount > 0
        if removed:
            self.audit(user_id, workspace_id, "team.deleted", team_id)
        return removed

    def get_team(self, team_id: str, user_id: str, workspace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM teams WHERE team_id = ? AND owner_user_id = ? AND workspace_id = ?",
                (team_id, user_id, workspace_id),
            ).fetchone()
        return self._team_row(row) if row else None

    @staticmethod
    def _team_row(row: Any) -> dict[str, Any]:
        item = dict(row)
        item["members"] = json.loads(item.pop("members_json") or "[]")
        return item

    def record_evaluation_run(
        self, suite: str, user_id: str, workspace_id: str, metrics: dict[str, Any], *,
        mode: str = "agent", agent_id: str = "", version_id: str = "", detail: dict[str, Any] | None = None,
        status: str = "completed",
    ) -> dict[str, Any]:
        run_id, now = f"eval_{secrets.token_hex(8)}", iso()
        with self._lock:
            self._connection.execute(
                "INSERT INTO evaluation_runs(run_id, suite, mode, agent_id, version_id, workspace_id, "
                "triggered_by, status, metrics_json, detail_json, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (run_id, suite, mode, agent_id, version_id, workspace_id, user_id, status,
                 json.dumps(metrics), json.dumps(detail or {}), now),
            )
            self._connection.commit()
        return {"run_id": run_id, "suite": suite, "mode": mode, "agent_id": agent_id,
                "version_id": version_id, "status": status, "metrics": metrics, "created_at": now}

    def evaluation_history(
        self, workspace_id: str, *, agent_id: str = "", version_id: str = "", limit: int = 50
    ) -> list[dict[str, Any]]:
        sql = "SELECT * FROM evaluation_runs WHERE workspace_id = ?"
        params: list[Any] = [workspace_id]
        if agent_id:
            sql += " AND agent_id = ?"; params.append(agent_id)
        if version_id:
            sql += " AND version_id = ?"; params.append(version_id)
        sql += " ORDER BY created_at DESC LIMIT ?"; params.append(max(1, min(limit, 200)))
        with self._lock:
            rows = self._connection.execute(sql, params).fetchall()
        return [
            {**dict(row), "metrics": json.loads(row["metrics_json"] or "{}"),
             "detail": json.loads(row["detail_json"] or "{}")}
            for row in rows
        ]

    def pending_approvals(self, user_id: str, workspace_id: str, *, all_workspace: bool = False) -> list[dict[str, Any]]:
        """Durable workflow runs paused awaiting a human decision."""
        sql = (
            "SELECT r.workflow_run_id, r.workflow_id, r.version_id, r.status, r.input_text, "
            "r.checkpoint_json, r.created_at, w.name AS workflow_name FROM workflow_runs r "
            "JOIN workflow_definitions w ON w.workflow_id = r.workflow_id "
            "WHERE r.status = 'awaiting_approval' AND r.workspace_id = ?"
        )
        params: list[Any] = [workspace_id]
        if not all_workspace:
            sql += " AND w.owner_user_id = ?"; params.append(user_id)
        sql += " ORDER BY r.created_at ASC"
        with self._lock:
            rows = self._connection.execute(sql, params).fetchall()
        items: list[dict[str, Any]] = []
        for row in rows:
            try:
                checkpoint = json.loads(row["checkpoint_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                checkpoint = {}
            awaiting = checkpoint.get("awaiting_approval") if isinstance(checkpoint.get("awaiting_approval"), dict) else {}
            items.append({
                "workflow_run_id": row["workflow_run_id"], "workflow_id": row["workflow_id"],
                "workflow_name": row["workflow_name"], "version_id": row["version_id"],
                "status": row["status"], "input": (row["input_text"] or "")[:400],
                "pending_node_id": checkpoint.get("pending_node_id") or awaiting.get("node_id") or "",
                "created_at": row["created_at"],
            })
        return items

    def publish_workflow_template(
        self, workflow_id: str, user_id: str, workspace_id: str, *,
        visibility: str = "workspace", category: str = "custom", tags: list[str] | None = None,
    ) -> dict[str, Any]:
        if visibility not in {"private", "workspace", "public"}:
            raise ValueError("Visibility must be private, workspace or public.")
        with self._lock:
            cursor = self._connection.execute(
                "UPDATE workflow_definitions SET visibility = ?, category = ?, tags_json = ?, updated_at = ? "
                "WHERE workflow_id = ? AND owner_user_id = ? AND workspace_id = ?",
                (visibility, category.strip()[:60] or "custom", json.dumps([str(t)[:40] for t in (tags or [])][:10]),
                 iso(), workflow_id, user_id, workspace_id),
            )
            self._connection.commit()
        if not cursor.rowcount:
            raise ValueError("Workflow not found in this workspace.")
        self.audit(user_id, workspace_id, "workflow.template_published", f"{workflow_id}:{visibility}")
        return self.workflow_graph(workflow_id, None, user_id, workspace_id) or {}

    def list_workflow_templates(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT w.workflow_id, w.name, w.owner_user_id, w.workspace_id, w.visibility, w.category, "
                "w.tags_json, w.source_workflow_id, w.created_at, w.updated_at, v.version_id, v.version, v.graph_json "
                "FROM workflow_definitions w JOIN workflow_versions v ON v.workflow_id = w.workflow_id "
                "WHERE ((w.owner_user_id = ? AND w.workspace_id = ?) "
                "OR (w.visibility IN ('workspace', 'public') AND w.workspace_id = ?) "
                "OR w.visibility = 'public') "
                "AND v.version = (SELECT MAX(v2.version) FROM workflow_versions v2 WHERE v2.workflow_id = w.workflow_id) "
                "ORDER BY w.updated_at DESC",
                (user_id, workspace_id, workspace_id),
            ).fetchall()
        items = []
        for row in rows:
            graph = json.loads(row["graph_json"] or "{}")
            nodes = graph.get("nodes") or []
            items.append({
                "workflow_id": row["workflow_id"], "name": row["name"], "visibility": row["visibility"],
                "category": row["category"], "tags": json.loads(row["tags_json"] or "[]"),
                "source_workflow_id": row["source_workflow_id"], "version": row["version"],
                "version_id": row["version_id"], "node_count": len(nodes),
                "mine": row["owner_user_id"] == user_id and row["workspace_id"] == workspace_id,
                "graph": graph, "created_at": row["created_at"], "updated_at": row["updated_at"],
            })
        return items

    def install_workflow_template(self, template_id: str, user_id: str, workspace_id: str) -> dict[str, Any]:
        templates = self.list_workflow_templates(user_id, workspace_id)
        template = next((t for t in templates if t["workflow_id"] == template_id), None)
        if not template:
            raise ValueError("Template not found or not visible in this workspace.")
        created = self.create_workflow_graph(
            user_id, workspace_id, f"{template['name']} (template)", template["graph"]
        )
        with self._lock:
            self._connection.execute(
                "UPDATE workflow_definitions SET source_workflow_id = ? WHERE workflow_id = ?",
                (template_id, created["workflow_id"]),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "workflow.template_installed", f"{template_id}->{created['workflow_id']}")
        return created

    def set_installation_config(self, installation_id: str, workspace_id: str, config: dict[str, Any]) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT config_json FROM agent_installations WHERE installation_id = ? AND workspace_id = ?",
                (installation_id, workspace_id),
            ).fetchone()
            if not row:
                return False
            try:
                merged = json.loads(row["config_json"] or "{}")
            except (TypeError, json.JSONDecodeError):
                merged = {}
            if not isinstance(merged, dict):
                merged = {}
            merged.update(config)
            self._connection.execute(
                "UPDATE agent_installations SET config_json = ? WHERE installation_id = ? AND workspace_id = ?",
                (json.dumps(merged), installation_id, workspace_id),
            )
            self._connection.commit()
        return True

    def remove_installation(self, installation_id: str, workspace_id: str) -> dict[str, Any] | None:
        """Remove an installation from the workspace.

        Execution traces and audit records live outside this table and are
        preserved; only the workspace association is deleted, so history and
        marketplace status stay consistent (agent becomes installable again).
        """
        with self._lock:
            row = self._connection.execute(
                "SELECT installation_id, agent_id, version_id, enabled, created_at "
                "FROM agent_installations WHERE installation_id = ? AND workspace_id = ?",
                (installation_id, workspace_id),
            ).fetchone()
            if not row:
                return None
            removed = dict(row)
            self._connection.execute(
                "DELETE FROM agent_installations WHERE installation_id = ? AND workspace_id = ?",
                (installation_id, workspace_id),
            )
            self._connection.commit()
        return removed

    # -- knowledge collections -------------------------------------------
    # Named, workspace-owned document groups. Membership is a stored list of
    # document ids (validated against the document store at write time);
    # agent installations may reference collections in their config and runs
    # resolve them to documents at execution time.

    @staticmethod
    def _collection_row(row: Any) -> dict[str, Any]:
        item = dict(row)
        try:
            item["document_ids"] = json.loads(item.pop("document_ids_json") or "[]")
        except (TypeError, json.JSONDecodeError):
            item["document_ids"] = []
        return item

    def create_collection(
        self, user_id: str, workspace_id: str, name: str, description: str, document_ids: list[str]
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Collection name is required.")
        collection_id, now = f"coll_{secrets.token_hex(8)}", iso()
        clean_docs = list(dict.fromkeys(str(value).strip() for value in document_ids if str(value).strip()))
        with self._lock:
            self._connection.execute(
                "INSERT INTO knowledge_collections(collection_id, owner_user_id, workspace_id, name, description, "
                "document_ids_json, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (collection_id, user_id, workspace_id, clean_name, description.strip(), json.dumps(clean_docs), now, now),
            )
            self._connection.commit()
        return self.collection(collection_id, user_id, workspace_id) or {}

    def collections(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT collection_id, owner_user_id, workspace_id, name, description, document_ids_json, "
                "created_at, updated_at FROM knowledge_collections WHERE owner_user_id = ? AND workspace_id = ? "
                "ORDER BY created_at DESC",
                (user_id, workspace_id),
            ).fetchall()
        return [self._collection_row(row) for row in rows]

    def collection(self, collection_id: str, user_id: str, workspace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT collection_id, owner_user_id, workspace_id, name, description, document_ids_json, "
                "created_at, updated_at FROM knowledge_collections WHERE collection_id = ? "
                "AND owner_user_id = ? AND workspace_id = ?",
                (collection_id, user_id, workspace_id),
            ).fetchone()
        return self._collection_row(row) if row else None

    def update_collection(
        self, collection_id: str, user_id: str, workspace_id: str, *,
        name: str | None = None, description: str | None = None, document_ids: list[str] | None = None,
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT collection_id FROM knowledge_collections WHERE collection_id = ? "
                "AND owner_user_id = ? AND workspace_id = ?",
                (collection_id, user_id, workspace_id),
            ).fetchone()
            if not row:
                return None
            updates: dict[str, str] = {}
            if name is not None:
                if not name.strip():
                    raise ValueError("Collection name is required.")
                updates["name"] = name.strip()
            if description is not None:
                updates["description"] = description.strip()
            if document_ids is not None:
                updates["document_ids_json"] = json.dumps(
                    list(dict.fromkeys(str(value).strip() for value in document_ids if str(value).strip()))
                )
            if updates:
                updates["updated_at"] = iso()
                assignments = ", ".join(f"{key} = ?" for key in updates)
                self._connection.execute(
                    f"UPDATE knowledge_collections SET {assignments} WHERE collection_id = ? "
                    "AND owner_user_id = ? AND workspace_id = ?",
                    (*updates.values(), collection_id, user_id, workspace_id),
                )
                self._connection.commit()
        return self.collection(collection_id, user_id, workspace_id)

    def delete_collection(self, collection_id: str, user_id: str, workspace_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM knowledge_collections WHERE collection_id = ? AND owner_user_id = ? AND workspace_id = ?",
                (collection_id, user_id, workspace_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def collection_document_ids(self, workspace_id: str, collection_ids: list[str]) -> list[str]:
        if not collection_ids:
            return []
        placeholders = ", ".join("?" for _ in collection_ids)
        with self._lock:
            rows = self._connection.execute(
                f"SELECT document_ids_json FROM knowledge_collections WHERE workspace_id = ? AND collection_id IN ({placeholders})",
                (workspace_id, *collection_ids),
            ).fetchall()
        merged: list[str] = []
        for row in rows:
            try:
                docs = json.loads(row["document_ids_json"] or "[]")
            except (TypeError, json.JSONDecodeError):
                docs = []
            for doc in docs if isinstance(docs, list) else []:
                if str(doc) not in merged:
                    merged.append(str(doc))
        return merged

    # -- external agent registry -------------------------------------------
    # The endpoint URL is the identity: re-submitting the same endpoint
    # updates that listing instead of creating a duplicate, and an update
    # only succeeds after verification passes again.

    @staticmethod
    def _external_row(row: Any) -> dict[str, Any]:
        item = dict(row)
        # Explicit mapping: ``verification_json`` must not collide with the
        # ``verification`` status column.
        for key, target in (
            ("skills_json", "skills"),
            ("capabilities_json", "capabilities"),
            ("verification_json", "verification_checks"),
            ("card_json", "card"),
        ):
            if key not in item:
                continue
            raw = item.pop(key)
            default: Any = [] if target in {"skills", "capabilities"} else {}
            try:
                item[target] = json.loads(raw or json.dumps(default))
            except ValueError:
                item[target] = default
        return item

    def upsert_external_agent(
        self,
        user_id: str,
        workspace_id: str,
        endpoint_url: str,
        listing: dict[str, Any],
        verification: dict[str, Any],
    ) -> dict[str, Any]:
        """Store a verified external agent listing for this workspace."""
        now = iso()
        status = str(verification.get("status") or "unverified")
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO external_agents (
                    endpoint_url, owner_user_id, workspace_id, name, summary, provider, version,
                    protocol_version, skills_json, capabilities_json, verification, verification_json,
                    card_json, created_at, updated_at, verified_at, rpc_url
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(endpoint_url) DO UPDATE SET
                    name = excluded.name,
                    summary = excluded.summary,
                    provider = excluded.provider,
                    version = excluded.version,
                    protocol_version = excluded.protocol_version,
                    skills_json = excluded.skills_json,
                    capabilities_json = excluded.capabilities_json,
                    verification = excluded.verification,
                    verification_json = excluded.verification_json,
                    card_json = excluded.card_json,
                    updated_at = excluded.updated_at,
                    verified_at = excluded.verified_at,
                    rpc_url = excluded.rpc_url
                """,
                (
                    endpoint_url,
                    user_id,
                    workspace_id,
                    str(listing.get("name") or endpoint_url)[:120],
                    str(listing.get("summary") or "")[:500],
                    str(listing.get("provider") or "")[:120],
                    str(listing.get("version") or "")[:40],
                    str(listing.get("protocol_version") or "")[:40],
                    json.dumps(listing.get("skills") or []),
                    json.dumps(listing.get("capabilities") or []),
                    status,
                    json.dumps(verification),
                    json.dumps(listing.get("card") or {}),
                    now,
                    now,
                    now if status in {"verified", "partial"} else None,
                    str(listing.get("rpc_url") or endpoint_url),
                ),
            )
            self._connection.commit()
        return self.external_agent(endpoint_url, workspace_id) or {}

    def external_agent(self, endpoint_url: str, workspace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM external_agents WHERE endpoint_url = ? AND workspace_id = ?",
                (endpoint_url, workspace_id),
            ).fetchone()
        return self._external_row(row) if row else None

    def external_agents(self, workspace_id: str, *, verification: str = "") -> list[dict[str, Any]]:
        query = "SELECT * FROM external_agents WHERE workspace_id = ?"
        params: list[Any] = [workspace_id]
        if verification:
            query += " AND verification = ?"
            params.append(verification)
        query += " ORDER BY updated_at DESC"
        with self._lock:
            rows = self._connection.execute(query, params).fetchall()
        return [self._external_row(row) for row in rows]

    def delete_external_agent(self, endpoint_url: str, workspace_id: str) -> bool:
        with self._lock:
            result = self._connection.execute(
                "DELETE FROM external_agents WHERE endpoint_url = ? AND workspace_id = ?",
                (endpoint_url, workspace_id),
            )
            self._connection.commit()
        return result.rowcount > 0

    def create_workflow_graph(
        self, user_id: str, workspace_id: str, name: str, graph: dict[str, Any]
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Give the workflow a name.")
        workflow_id, version_id, now = f"wfg_{secrets.token_hex(8)}", f"wfv_{secrets.token_hex(8)}", iso()
        with self._lock:
            self._connection.execute(
                "INSERT INTO workflow_definitions(workflow_id, owner_user_id, workspace_id, name, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (workflow_id, user_id, workspace_id, clean_name, now, now),
            )
            self._connection.execute(
                "INSERT INTO workflow_versions(version_id, workflow_id, version, graph_json, created_at) "
                "VALUES (?, ?, 1, ?, ?)",
                (version_id, workflow_id, json.dumps(graph), now),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "workflow.graph_created", workflow_id)
        return {
            "workflow_id": workflow_id,
            "version_id": version_id,
            "version": 1,
            "name": clean_name,
            "graph": graph,
            "created_at": now,
        }

    def workflow_graphs(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT w.workflow_id, w.name, w.created_at, v.version_id, v.version, v.graph_json, "
                "v.created_at AS version_created_at FROM workflow_definitions w "
                "JOIN workflow_versions v ON v.workflow_id = w.workflow_id "
                "WHERE w.owner_user_id = ? AND w.workspace_id = ? "
                "AND v.version = (SELECT MAX(v2.version) FROM workflow_versions v2 "
                "WHERE v2.workflow_id = w.workflow_id) ORDER BY w.updated_at DESC",
                (user_id, workspace_id),
            ).fetchall()
        return [{**dict(row), "graph": json.loads(row["graph_json"])} for row in rows]

    def workflow_graph(
        self, workflow_id: str, version_id: str | None, user_id: str, workspace_id: str
    ) -> dict[str, Any] | None:
        query = (
            "SELECT w.workflow_id, w.name, w.owner_user_id, w.workspace_id, v.version_id, v.version, v.graph_json "
            "FROM workflow_definitions w JOIN workflow_versions v ON v.workflow_id = w.workflow_id "
            "WHERE w.workflow_id = ? AND w.owner_user_id = ? AND w.workspace_id = ?"
        )
        params: list[Any] = [workflow_id, user_id, workspace_id]
        if version_id:
            query += " AND v.version_id = ?"
            params.append(version_id)
        else:
            query += (
                " AND v.version = (SELECT MAX(v2.version) FROM workflow_versions v2 "
                "WHERE v2.workflow_id = w.workflow_id)"
            )
        with self._lock:
            row = self._connection.execute(query, params).fetchone()
        if not row:
            return None
        item = dict(row)
        item["graph"] = json.loads(item.pop("graph_json"))
        return item

    def start_workflow_run(
        self, workflow_id: str, version_id: str, user_id: str, workspace_id: str, input_text: str
    ) -> str:
        run_id, now = f"wrun_{secrets.token_hex(8)}", iso()
        with self._lock:
            self._connection.execute(
                "INSERT INTO workflow_runs(workflow_run_id, workflow_id, version_id, actor_user_id, "
                "workspace_id, status, input_text, created_at) VALUES (?, ?, ?, ?, ?, 'running', ?, ?)",
                (run_id, workflow_id, version_id, user_id, workspace_id, input_text, now),
            )
            self._connection.commit()
        return run_id

    def finish_workflow_run(self, run_id: str, workspace_id: str, status: str, result: dict[str, Any]) -> None:
        with self._lock:
            self._connection.execute(
                "UPDATE workflow_runs SET status = ?, result_json = ?, finished_at = ? "
                "WHERE workflow_run_id = ? AND workspace_id = ?",
                (status, json.dumps(result, default=str), iso(), run_id, workspace_id),
            )
            self._connection.commit()

    def update_workflow_run(
        self,
        run_id: str,
        workspace_id: str,
        *,
        status: str | None = None,
        result: dict[str, Any] | None = None,
        checkpoint: dict[str, Any] | None = None,
        pause_requested: bool | None = None,
        finished: bool = False,
    ) -> None:
        sets: list[str] = []
        params: list[Any] = []
        if status is not None:
            sets.append("status = ?")
            params.append(status)
        if result is not None:
            sets.append("result_json = ?")
            params.append(json.dumps(result, default=str))
        if checkpoint is not None:
            sets.append("checkpoint_json = ?")
            params.append(json.dumps(checkpoint, default=str))
        if pause_requested is not None:
            sets.append("pause_requested = ?")
            params.append(int(pause_requested))
        if finished:
            sets.append("finished_at = ?")
            params.append(iso())
        if not sets:
            return
        params.extend([run_id, workspace_id])
        with self._lock:
            self._connection.execute(
                f"UPDATE workflow_runs SET {', '.join(sets)} WHERE workflow_run_id = ? AND workspace_id = ?",  # noqa: S608
                params,
            )
            self._connection.commit()

    def workflow_run_checkpoint(self, run_id: str, workspace_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._connection.execute(
                "SELECT checkpoint_json, pause_requested FROM workflow_runs "
                "WHERE workflow_run_id = ? AND workspace_id = ?",
                (run_id, workspace_id),
            ).fetchone()
        if not row:
            return {}
        try:
            checkpoint = json.loads(row["checkpoint_json"] or "{}")
        except ValueError:
            checkpoint = {}
        if isinstance(checkpoint, dict):
            checkpoint["pause_requested"] = bool(row["pause_requested"])
            return checkpoint
        return {"pause_requested": bool(row["pause_requested"])}

    def workflow_runs(self, workflow_id: str, user_id: str, workspace_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT r.workflow_run_id, r.workflow_id, r.version_id, r.status, r.input_text, "
                "r.result_json, r.created_at, r.finished_at FROM workflow_runs r "
                "JOIN workflow_definitions w ON w.workflow_id = r.workflow_id "
                "WHERE r.workflow_id = ? AND w.owner_user_id = ? AND r.workspace_id = ? "
                "ORDER BY r.created_at DESC LIMIT ?",
                (workflow_id, user_id, workspace_id, max(1, min(limit, 100))),
            ).fetchall()
        return [{**dict(row), "result": json.loads(row["result_json"])} for row in rows]

    def workflow_run(self, run_id: str, user_id: str, workspace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT r.workflow_run_id, r.workflow_id, r.version_id, r.status, r.input_text, "
                "r.result_json, r.created_at, r.finished_at FROM workflow_runs r "
                "JOIN workflow_definitions w ON w.workflow_id = r.workflow_id "
                "WHERE r.workflow_run_id = ? AND w.owner_user_id = ? AND r.workspace_id = ?",
                (run_id, user_id, workspace_id),
            ).fetchone()
        return {**dict(row), "result": json.loads(row["result_json"])} if row else None

    def workflow_run_detail(self, run_id: str, user_id: str, workspace_id: str) -> dict[str, Any] | None:
        """Full run row incl. checkpoint + pause flag, owner-scoped."""
        with self._lock:
            row = self._connection.execute(
                "SELECT r.workflow_run_id, r.workflow_id, r.version_id, r.actor_user_id, r.workspace_id, "
                "r.status, r.input_text, r.result_json, r.created_at, r.finished_at, r.checkpoint_json, "
                "r.pause_requested FROM workflow_runs r "
                "JOIN workflow_definitions w ON w.workflow_id = r.workflow_id "
                "WHERE r.workflow_run_id = ? AND w.owner_user_id = ? AND r.workspace_id = ?",
                (run_id, user_id, workspace_id),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        try:
            item["result"] = json.loads(item.pop("result_json") or "{}")
        except ValueError:
            item["result"] = {}
        try:
            item["checkpoint"] = json.loads(item.pop("checkpoint_json") or "{}")
        except ValueError:
            item["checkpoint"] = {}
        item["pause_requested"] = bool(item.get("pause_requested"))
        return item

    @staticmethod
    def validate_webhook_url(url: str) -> None:
        validate_webhook_url(url)

    def user(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT user_id, email, display_name, is_admin, created_at FROM users WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        return dict(row) if row else None

    def user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute("SELECT * FROM users WHERE lower(email) = lower(?)", (email,)).fetchone()
        return dict(row) if row else None

    def create_user(self, email: str, password: str, display_name: str, workspace_name: str = "") -> dict[str, Any]:
        normalized = email.strip().lower()
        if not normalized or "@" not in normalized:
            raise ValueError("Enter a valid email address.")
        if len(password) < 8:
            raise ValueError("Use at least 8 characters for the password.")
        if self.user_by_email(normalized):
            raise ValueError("An account with that email already exists.")
        user_id = f"user_{secrets.token_hex(8)}"
        workspace_id = f"ws_{secrets.token_hex(8)}"
        now = iso()
        name = display_name.strip() or normalized.split("@")[0]
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO users (user_id, email, display_name, password_hash, is_admin, created_at)
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                (user_id, normalized, name, hash_password(password), now),
            )
            self._connection.execute(
                "INSERT INTO workspaces (workspace_id, name, created_at) VALUES (?, ?, ?)",
                (workspace_id, workspace_name.strip() or f"{name}'s workspace", now),
            )
            self._connection.execute(
                "INSERT INTO memberships (user_id, workspace_id, role) VALUES (?, ?, 'admin')",
                (user_id, workspace_id),
            )
            self._connection.execute(
                """
                INSERT INTO settings
                    (user_id, theme, offline_mode, notifications, high_contrast, workspace_id, updated_at)
                VALUES (?, 'dark', 1, 1, 0, ?, ?)
                """,
                (user_id, workspace_id, now),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "account.created", normalized)
        self.notify(user_id, workspace_id, "Account ready", "Your workspace is ready for saved tasks and favorites.")
        return {"user": self.user(user_id), "workspace_id": workspace_id}

    def login(self, email: str, password: str) -> tuple[str, dict[str, Any]] | None:
        row = self.user_by_email(email)
        if not row or not verify_password(password, row["password_hash"]):
            return None
        token = secrets.token_urlsafe(32)
        hashed = hashlib.sha256(token.encode("utf-8")).hexdigest()
        now = utcnow()
        with self._lock:
            self._connection.execute(
                "INSERT INTO sessions (token, user_id, created_at, expires_at) VALUES (?, ?, ?, ?)",
                (hashed, row["user_id"], now.isoformat(), (now + timedelta(days=SESSION_DAYS)).isoformat()),
            )
            self._connection.execute("DELETE FROM sessions WHERE expires_at < ?", (now.isoformat(),))
            self._connection.commit()
        return token, self.user(row["user_id"]) or {}

    def logout(self, token: str | None) -> None:
        if not token:
            return
        hashed = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._lock:
            self._connection.execute("DELETE FROM sessions WHERE token = ?", (hashed,))
            self._connection.commit()

    def session_user(self, token: str | None) -> dict[str, Any] | None:
        if not token:
            return None
        hashed = hashlib.sha256(token.encode("utf-8")).hexdigest()
        with self._lock:
            row = self._connection.execute(
                """
                SELECT u.user_id, u.email, u.display_name, u.is_admin, u.created_at, s.expires_at
                FROM sessions s JOIN users u ON u.user_id = s.user_id
                WHERE s.token = ?
                """,
                (hashed,),
            ).fetchone()
        if not row or row["expires_at"] < utcnow().isoformat():
            return None
        return dict(row)

    def workspaces(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT w.workspace_id, w.name, m.role, w.created_at
                FROM memberships m JOIN workspaces w ON w.workspace_id = m.workspace_id
                WHERE m.user_id = ? ORDER BY w.created_at
                """,
                (user_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def workspace(self, workspace_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT workspace_id, name, created_at FROM workspaces WHERE workspace_id = ?",
                (workspace_id,),
            ).fetchone()
        return dict(row) if row else None

    def create_workspace(self, user_id: str, name: str) -> dict[str, Any]:
        clean = name.strip()
        if not clean:
            raise ValueError("Give the workspace a name.")
        workspace_id = f"ws_{secrets.token_hex(8)}"
        now = iso()
        with self._lock:
            self._connection.execute(
                "INSERT INTO workspaces (workspace_id, name, created_at) VALUES (?, ?, ?)",
                (workspace_id, clean, now),
            )
            self._connection.execute(
                "INSERT INTO memberships (user_id, workspace_id, role) VALUES (?, ?, 'admin')",
                (user_id, workspace_id),
            )
            self._connection.commit()
        return {"workspace_id": workspace_id, "name": clean, "role": "admin", "created_at": now}

    def member_role(self, user_id: str, workspace_id: str) -> str:
        with self._lock:
            row = self._connection.execute(
                "SELECT role FROM memberships WHERE user_id = ? AND workspace_id = ?",
                (user_id, workspace_id),
            ).fetchone()
        return str(row["role"]) if row else "viewer"

    # -- workspace member management (admin-gated at the route layer) -----------

    def list_members(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT m.user_id, m.role, u.email, u.display_name FROM memberships m "
                "JOIN users u ON u.user_id = m.user_id WHERE m.workspace_id = ? ORDER BY m.role, u.email",
                (workspace_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def _admin_count(self, workspace_id: str) -> int:
        row = self._connection.execute(
            "SELECT COUNT(*) AS c FROM memberships WHERE workspace_id = ? AND role = 'admin'",
            (workspace_id,),
        ).fetchone()
        return int(row["c"] or 0)

    def add_member(self, workspace_id: str, email: str, role: str, actor_user_id: str) -> dict[str, Any]:
        clean_role = role if role in {"admin", "member", "viewer"} else "member"
        clean_email = str(email or "").strip().lower()
        with self._lock:
            user = self._connection.execute(
                "SELECT user_id, display_name FROM users WHERE lower(email) = ?", (clean_email,)
            ).fetchone()
            if not user:
                raise ValueError("No registered user with that email yet — ask them to create an account first.")
            self._connection.execute(
                "INSERT INTO memberships (user_id, workspace_id, role) VALUES (?, ?, ?) "
                "ON CONFLICT(user_id, workspace_id) DO UPDATE SET role = excluded.role",
                (str(user["user_id"]), workspace_id, clean_role),
            )
            self._connection.commit()
        self.audit(actor_user_id, workspace_id, "workspace.member_added", f"{clean_email}:{clean_role}")
        return {"user_id": str(user["user_id"]), "email": clean_email,
                "display_name": str(user["display_name"]), "role": clean_role}

    def set_member_role(self, workspace_id: str, target_user_id: str, role: str, actor_user_id: str) -> dict[str, Any]:
        clean_role = role if role in {"admin", "member", "viewer"} else "member"
        with self._lock:
            row = self._connection.execute(
                "SELECT role FROM memberships WHERE user_id = ? AND workspace_id = ?",
                (target_user_id, workspace_id),
            ).fetchone()
            if not row:
                raise ValueError("That user is not a member of this workspace.")
            if row["role"] == "admin" and clean_role != "admin" and self._admin_count(workspace_id) <= 1:
                raise ValueError("Cannot demote the last workspace admin.")
            self._connection.execute(
                "UPDATE memberships SET role = ? WHERE user_id = ? AND workspace_id = ?",
                (clean_role, target_user_id, workspace_id),
            )
            self._connection.commit()
        self.audit(actor_user_id, workspace_id, "workspace.member_role_changed", f"{target_user_id}:{clean_role}")
        return {"user_id": target_user_id, "role": clean_role}

    def remove_member(self, workspace_id: str, target_user_id: str, actor_user_id: str) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT role FROM memberships WHERE user_id = ? AND workspace_id = ?",
                (target_user_id, workspace_id),
            ).fetchone()
            if not row:
                return False
            if row["role"] == "admin" and self._admin_count(workspace_id) <= 1:
                raise ValueError("Cannot remove the last workspace admin.")
            if target_user_id == actor_user_id:
                raise ValueError("You cannot remove yourself; ask another admin.")
            cursor = self._connection.execute(
                "DELETE FROM memberships WHERE user_id = ? AND workspace_id = ?",
                (target_user_id, workspace_id),
            )
            self._connection.commit()
        if cursor.rowcount:
            self.audit(actor_user_id, workspace_id, "workspace.member_removed", target_user_id)
        return cursor.rowcount > 0

    def preferred_workspace(self, user_id: str) -> str:
        with self._lock:
            row = self._connection.execute("SELECT workspace_id FROM settings WHERE user_id = ?", (user_id,)).fetchone()
        workspace_id = str(row["workspace_id"]) if row else ""
        if workspace_id and self.member_role(user_id, workspace_id) != "viewer":
            return workspace_id
        rows = self.workspaces(user_id)
        for workspace in rows:
            if workspace["role"] != "viewer":
                return str(workspace["workspace_id"])
        return str(rows[0]["workspace_id"]) if rows else DEMO_WORKSPACE_ID

    def settings(self, user_id: str) -> dict[str, Any]:
        with self._lock:
            row = self._connection.execute("SELECT * FROM settings WHERE user_id = ?", (user_id,)).fetchone()
        if not row:
            now = iso()
            with self._lock:
                self._connection.execute(
                    """
                    INSERT INTO settings
                        (user_id, theme, offline_mode, notifications, email_notifications,
                         high_contrast, workspace_id, updated_at)
                    VALUES (?, 'dark', 1, 1, 0, 0, ?, ?)
                    """,
                    (user_id, self.preferred_workspace(user_id), now),
                )
                self._connection.commit()
            row = self._connection.execute("SELECT * FROM settings WHERE user_id = ?", (user_id,)).fetchone()
        data = dict(row)
        data["offline_mode"] = bool(data["offline_mode"])
        data["notifications"] = bool(data["notifications"])
        data["email_notifications"] = bool(data.get("email_notifications", 0))
        data["high_contrast"] = bool(data["high_contrast"])
        return data

    def update_settings(self, user_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        current = self.settings(user_id)
        theme = str(payload.get("theme", current["theme"]))
        if theme not in {"dark", "light", "contrast", "system"}:
            theme = "dark"
        workspace_id = str(payload.get("workspace_id", current["workspace_id"]))
        if self.member_role(user_id, workspace_id) == "viewer":
            workspace_id = current["workspace_id"]
        with self._lock:
            self._connection.execute(
                """
                UPDATE settings SET theme = ?, offline_mode = ?, notifications = ?,
                    email_notifications = ?, high_contrast = ?, workspace_id = ?, updated_at = ?
                WHERE user_id = ?
                """,
                (
                    theme,
                    int(bool(payload.get("offline_mode", current["offline_mode"]))),
                    int(bool(payload.get("notifications", current["notifications"]))),
                    int(bool(payload.get("email_notifications", current["email_notifications"]))),
                    int(bool(payload.get("high_contrast", current["high_contrast"]))),
                    workspace_id,
                    iso(),
                    user_id,
                ),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "settings.updated", "Preferences saved.")
        return self.settings(user_id)

    def favorites(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT tool_id, note, tags, created_at FROM favorites
                WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC
                """,
                (user_id, workspace_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def save_favorite(
        self, user_id: str, workspace_id: str, tool_id: str, note: str = "", tags: str = ""
    ) -> dict[str, Any]:
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO favorites (user_id, workspace_id, tool_id, note, tags, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, workspace_id, tool_id) DO UPDATE SET
                    note = excluded.note, tags = excluded.tags
                """,
                (user_id, workspace_id, tool_id, note, tags, iso()),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "tool.saved", tool_id)
        return {"tool_id": tool_id, "note": note, "tags": tags}

    def remove_favorite(self, user_id: str, workspace_id: str, tool_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM favorites WHERE user_id = ? AND workspace_id = ? AND tool_id = ?",
                (user_id, workspace_id, tool_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def saved_tasks(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT saved_id, task_id, title, created_at FROM saved_tasks
                WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC
                """,
                (user_id, workspace_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def save_task(self, user_id: str, workspace_id: str, task_id: str, title: str) -> dict[str, Any]:
        saved_id = f"save_{secrets.token_hex(8)}"
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO saved_tasks (saved_id, user_id, workspace_id, task_id, title, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, workspace_id, task_id) DO UPDATE SET title = excluded.title
                """,
                (saved_id, user_id, workspace_id, task_id, title, iso()),
            )
            self._connection.commit()
            row = self._connection.execute(
                """
                SELECT saved_id, task_id, title, created_at FROM saved_tasks
                WHERE user_id = ? AND workspace_id = ? AND task_id = ?
                """,
                (user_id, workspace_id, task_id),
            ).fetchone()
        self.audit(user_id, workspace_id, "task.saved", task_id)
        return dict(row) if row else {"saved_id": saved_id, "task_id": task_id, "title": title}

    def remove_saved_task(self, user_id: str, workspace_id: str, task_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM saved_tasks WHERE user_id = ? AND workspace_id = ? AND task_id = ?",
                (user_id, workspace_id, task_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def workflows(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT workflow_id, name, task, document_id, plan_json, created_at FROM workflows
                WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC
                """,
                (user_id, workspace_id),
            ).fetchall()
        return [dict(row) for row in rows]

    def save_workflow(
        self,
        user_id: str,
        workspace_id: str,
        name: str,
        task: str,
        document_id: str | None,
        plan: dict[str, Any] | None,
    ) -> dict[str, Any]:
        workflow_id = f"flow_{secrets.token_hex(8)}"
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO workflows
                    (workflow_id, user_id, workspace_id, name, task, document_id, plan_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    workflow_id,
                    user_id,
                    workspace_id,
                    name.strip() or "Saved workflow",
                    task,
                    document_id,
                    json.dumps(plan or {}, default=str),
                    iso(),
                ),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "workflow.saved", workflow_id)
        return {
            "workflow_id": workflow_id,
            "name": name.strip() or "Saved workflow",
            "task": task,
            "document_id": document_id,
        }

    def remove_workflow(self, user_id: str, workspace_id: str, workflow_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM workflows WHERE user_id = ? AND workspace_id = ? AND workflow_id = ?",
                (user_id, workspace_id, workflow_id),
            )
            removed = cursor.rowcount > 0
            # Studio (graph) workflows live in workflow_definitions. Runs
            # reference workflow_versions (FK), so a user-initiated delete
            # removes the workflow's runs first, then versions, then the
            # definition (versions also cascade from the definition).
            cursor = self._connection.execute(
                "DELETE FROM workflow_runs WHERE workflow_id = ?",
                (workflow_id,),
            )
            cursor = self._connection.execute(
                "DELETE FROM workflow_versions WHERE workflow_id = ?",
                (workflow_id,),
            )
            cursor = self._connection.execute(
                "DELETE FROM workflow_definitions WHERE owner_user_id = ? AND workspace_id = ? AND workflow_id = ?",
                (user_id, workspace_id, workflow_id),
            )
            removed = removed or cursor.rowcount > 0
            self._connection.commit()
        return removed

    def share(self, task_id: str) -> str:
        with self._lock:
            row = self._connection.execute("SELECT token FROM shares WHERE task_id = ?", (task_id,)).fetchone()
            if row:
                return str(row["token"])
            token = secrets.token_urlsafe(12)
            self._connection.execute(
                "INSERT INTO shares (token, task_id, created_at) VALUES (?, ?, ?)",
                (token, task_id, iso()),
            )
            self._connection.commit()
        return token

    def shared_task(self, token: str) -> str | None:
        with self._lock:
            row = self._connection.execute("SELECT task_id FROM shares WHERE token = ?", (token,)).fetchone()
        return str(row["task_id"]) if row else None

    def record_task_feedback(self, task_id: str, user_id: str, workspace_id: str, useful: bool) -> dict[str, Any]:
        created_at = iso()
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO task_feedback (task_id, user_id, workspace_id, useful, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(task_id, user_id) DO UPDATE SET
                    workspace_id = excluded.workspace_id,
                    useful = excluded.useful,
                    created_at = excluded.created_at
                """,
                (task_id, user_id, workspace_id, int(useful), created_at),
            )
            self._connection.commit()
        return {"task_id": task_id, "useful": useful, "created_at": created_at}

    def shared_task_ids(self) -> set[str]:
        """Task ids whose owners explicitly published them via a share link."""
        with self._lock:
            rows = self._connection.execute("SELECT DISTINCT task_id FROM shares").fetchall()
        return {str(row["task_id"]) for row in rows}

    def feedback_summary(self) -> dict[str, Any]:
        """Aggregate visitor ratings over publicly shared tasks only.

        Ratings left on a private task belong to that user and must never be
        rolled up into a metric the installation publishes.
        """
        with self._lock:
            row = self._connection.execute(
                """
                SELECT COUNT(*) AS total, COALESCE(SUM(useful), 0) AS useful
                FROM task_feedback
                WHERE EXISTS (SELECT 1 FROM shares WHERE shares.task_id = task_feedback.task_id)
                """
            ).fetchone()
        total = int(row["total"] or 0)
        useful = int(row["useful"] or 0)
        return {
            "feedback_count": total,
            "useful_rate": round(useful / total, 3) if total else None,
            "feedback_basis": "visitor ratings; early sample" if total < 30 else "visitor ratings",
        }

    def audit(self, user_id: str, workspace_id: str, action: str, detail: str = "") -> None:
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO audit_log (user_id, workspace_id, action, detail, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (user_id, workspace_id, action, detail, iso()),
            )
            self._connection.commit()

    def completed_task_owners(self) -> dict[str, tuple[str, str]]:
        """Recover task ownership from task-completed audit events on older installs."""
        with self._lock:
            rows = self._connection.execute(
                "SELECT user_id, workspace_id, detail FROM audit_log "
                "WHERE action = 'task.completed' ORDER BY id"
            ).fetchall()
        owners: dict[str, tuple[str, str]] = {}
        for row in rows:
            task_id = str(row["detail"] or "").strip()
            if task_id:
                owners[task_id] = (str(row["user_id"]), str(row["workspace_id"]))
        return owners

    def audit_log(self, user_id: str, workspace_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT action, detail, created_at FROM audit_log
                WHERE user_id = ? AND workspace_id = ? ORDER BY id DESC LIMIT ?
                """,
                (user_id, workspace_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def notify(self, user_id: str, workspace_id: str, title: str, body: str, kind: str = "info") -> None:
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO notifications (user_id, workspace_id, title, body, kind, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, workspace_id, title, body, kind, iso()),
            )
            self._connection.commit()
        self._deliver_email(user_id, title, body)

    def _deliver_email(self, user_id: str, subject: str, body: str) -> None:
        host = str(self.smtp.get("host") or "")
        if not host:
            return
        if not self.settings(user_id).get("email_notifications"):
            return
        with self._lock:
            row = self._connection.execute(
                "SELECT email FROM users WHERE user_id = ?", (user_id,)
            ).fetchone()
        if not row:
            return
        recipient = str(row["email"])
        smtp = dict(self.smtp)
        threading.Thread(
            target=_send_email, args=(smtp, recipient, subject, body), daemon=True
        ).start()

    def notifications(self, user_id: str, workspace_id: str, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT id, title, body, kind, read_at, created_at FROM notifications
                WHERE user_id = ? AND workspace_id = ? ORDER BY id DESC LIMIT ?
                """,
                (user_id, workspace_id, limit),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_notifications_read(self, user_id: str, workspace_id: str, ids: list[int] | None = None) -> int:
        with self._lock:
            if ids:
                placeholders = ",".join("?" for _ in ids)
                cursor = self._connection.execute(
                    f"""
                    UPDATE notifications SET read_at = ?
                    WHERE user_id = ? AND workspace_id = ? AND read_at IS NULL
                      AND id IN ({placeholders})
                    """,
                    (iso(), user_id, workspace_id, *ids),
                )
            else:
                cursor = self._connection.execute(
                    """
                    UPDATE notifications SET read_at = ?
                    WHERE user_id = ? AND workspace_id = ? AND read_at IS NULL
                    """,
                    (iso(), user_id, workspace_id),
                )
            self._connection.commit()
        return cursor.rowcount

    def feature_flags(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT name, enabled, description FROM feature_flags ORDER BY name"
            ).fetchall()
        return [{**dict(row), "enabled": bool(row["enabled"])} for row in rows]

    def set_feature_flag(self, name: str, enabled: bool) -> dict[str, Any] | None:
        with self._lock:
            self._connection.execute("UPDATE feature_flags SET enabled = ? WHERE name = ?", (int(enabled), name))
            self._connection.commit()
            row = self._connection.execute(
                "SELECT name, enabled, description FROM feature_flags WHERE name = ?", (name,)
            ).fetchone()
        return {**dict(row), "enabled": bool(row["enabled"])} if row else None

    def webhooks(self, user_id: str, workspace_id: str, include_secret: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT webhook_id, url, event, created_at, secret FROM webhooks
                WHERE user_id = ? AND workspace_id = ? ORDER BY created_at DESC
                """,
                (user_id, workspace_id),
            ).fetchall()
        result = [dict(row) for row in rows]
        if not include_secret:
            for item in result:
                item.pop("secret", None)
        return result

    def add_webhook(self, user_id: str, workspace_id: str, url: str, event: str) -> dict[str, Any]:
        if not url.startswith(("http://", "https://")):
            raise ValueError("Webhook URLs must start with http:// or https://.")
        validate_webhook_url(url)
        webhook_id = f"hook_{secrets.token_hex(8)}"
        secret = secrets.token_urlsafe(32)
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO webhooks (webhook_id, user_id, workspace_id, url, event, secret, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (webhook_id, user_id, workspace_id, url, event, secret, iso()),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "webhook.created", url)
        return {"webhook_id": webhook_id, "url": url, "event": event, "secret": secret}

    def remove_webhook(self, user_id: str, workspace_id: str, webhook_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM webhooks WHERE user_id = ? AND workspace_id = ? AND webhook_id = ?",
                (user_id, workspace_id, webhook_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def scheduled_runs(self, user_id: str, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT schedule_id, task, cadence, next_run_at, enabled, workflow_id,
                       last_run_at, last_status, last_result_id, last_error, trigger_secret, created_at
                FROM scheduled_runs WHERE user_id = ? AND workspace_id = ?
                ORDER BY created_at DESC
                """,
                (user_id, workspace_id),
            ).fetchall()
        return [{**dict(row), "enabled": bool(row["enabled"])} for row in rows]

    def add_scheduled_run(self, user_id: str, workspace_id: str, task: str, cadence: str, workflow_id: str = "") -> dict[str, Any]:
        clean = task.strip()
        if len(clean) < 3:
            raise ValueError("Describe the task to run.")
        cadence = cadence if cadence in {"hourly", "daily", "weekly"} else "daily"
        next_run = utcnow() + timedelta(hours=1 if cadence == "hourly" else 24 if cadence == "daily" else 168)
        schedule_id = f"sched_{secrets.token_hex(8)}"
        trigger_secret = secrets.token_hex(20)
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO scheduled_runs
                    (schedule_id, user_id, workspace_id, task, cadence, next_run_at, enabled, workflow_id, trigger_secret, created_at)
                VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?)
                """,
                (schedule_id, user_id, workspace_id, clean, cadence, next_run.isoformat(), workflow_id or "", trigger_secret, iso()),
            )
            self._connection.commit()
        self.audit(user_id, workspace_id, "schedule.created", schedule_id)
        return {"schedule_id": schedule_id, "task": clean, "cadence": cadence, "next_run_at": next_run.isoformat(), "workflow_id": workflow_id or "", "trigger_secret": trigger_secret}

    def remove_scheduled_run(self, user_id: str, workspace_id: str, schedule_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM scheduled_runs WHERE user_id = ? AND workspace_id = ? AND schedule_id = ?",
                (user_id, workspace_id, schedule_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def update_scheduled_run(
        self,
        user_id: str,
        workspace_id: str,
        schedule_id: str,
        *,
        task: str | None = None,
        cadence: str | None = None,
        enabled: bool | None = None,
        workflow_id: str | None = None,
    ) -> dict[str, Any] | None:
        updates: dict[str, Any] = {}
        if task is not None:
            clean = task.strip()
            if len(clean) < 3:
                raise ValueError("Describe the task to run.")
            updates["task"] = clean
        if cadence is not None:
            if cadence not in {"hourly", "daily", "weekly"}:
                raise ValueError("Cadence must be hourly, daily or weekly.")
            updates["cadence"] = cadence
        if enabled is not None:
            updates["enabled"] = 1 if enabled else 0
        if workflow_id is not None:
            updates["workflow_id"] = workflow_id
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM scheduled_runs WHERE schedule_id = ? AND user_id = ? AND workspace_id = ?",
                (schedule_id, user_id, workspace_id),
            ).fetchone()
            if row is None:
                return None
            if cadence is not None and cadence != row["cadence"]:
                hours = 1 if cadence == "hourly" else 24 if cadence == "daily" else 168
                updates["next_run_at"] = (utcnow() + timedelta(hours=hours)).isoformat()
            if updates:
                assignments = ", ".join(f"{col} = ?" for col in updates)
                self._connection.execute(
                    f"UPDATE scheduled_runs SET {assignments} WHERE schedule_id = ?",
                    (*updates.values(), schedule_id),
                )
                self._connection.commit()
            updated = self._connection.execute(
                "SELECT schedule_id, task, cadence, next_run_at, enabled, workflow_id, last_run_at, last_status, last_result_id, last_error, trigger_secret, created_at FROM scheduled_runs WHERE schedule_id = ?",
                (schedule_id,),
            ).fetchone()
        self.audit(user_id, workspace_id, "schedule.updated", schedule_id)
        return {**dict(updated), "enabled": bool(updated["enabled"])}

    def due_schedules(self, now: datetime | None = None) -> list[dict[str, Any]]:
        moment = (now or utcnow()).isoformat()
        with self._lock:
            rows = self._connection.execute(
                """
                SELECT * FROM scheduled_runs
                WHERE enabled = 1 AND next_run_at <= ? ORDER BY next_run_at LIMIT 10
                """,
                (moment,),
            ).fetchall()
        return [dict(row) for row in rows]

    def mark_schedule_ran(self, schedule_id: str, cadence: str) -> None:
        hours = 1 if cadence == "hourly" else 24 if cadence == "daily" else 168
        with self._lock:
            self._connection.execute(
                "UPDATE scheduled_runs SET next_run_at = ? WHERE schedule_id = ?",
                ((utcnow() + timedelta(hours=hours)).isoformat(), schedule_id),
            )
            self._connection.commit()

    def record_schedule_outcome(self, schedule_id: str, cadence: str, status: str, result_id: str, error: str = "", *, bump_next: bool = True) -> None:
        """Persist the last run's outcome + bump next_run_at (history for the UI)."""
        hours = 1 if cadence == "hourly" else 24 if cadence == "daily" else 168
        with self._lock:
            if bump_next:
                self._connection.execute(
                    "UPDATE scheduled_runs SET next_run_at = ?, last_run_at = ?, last_status = ?, "
                    "last_result_id = ?, last_error = ? WHERE schedule_id = ?",
                    ((utcnow() + timedelta(hours=hours)).isoformat(), iso(), status[:40],
                     result_id[:120], (error or "")[:300], schedule_id),
                )
            else:
                self._connection.execute(
                    "UPDATE scheduled_runs SET last_run_at = ?, last_status = ?, "
                    "last_result_id = ?, last_error = ? WHERE schedule_id = ?",
                    (iso(), status[:40], result_id[:120], (error or "")[:300], schedule_id),
                )
            self._connection.commit()

    def schedule_by_id(self, schedule_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM scheduled_runs WHERE schedule_id = ?", (schedule_id,)
            ).fetchone()
        return dict(row) if row else None

    def overrides(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT tool_id, field_name, value, updated_at FROM provider_overrides ORDER BY tool_id"
            ).fetchall()
        return [dict(row) for row in rows]

    def set_override(self, tool_id: str, field_name: str, value: str) -> dict[str, Any]:
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO provider_overrides (tool_id, field_name, value, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(tool_id, field_name) DO UPDATE SET
                    value = excluded.value, updated_at = excluded.updated_at
                """,
                (tool_id, field_name, value, iso()),
            )
            self._connection.commit()
        return {"tool_id": tool_id, "field_name": field_name, "value": value}

    def set_api_key(self, user_id: str, provider: str, key: str) -> None:
        if not provider.strip() or not key.strip():
            raise ValueError("Choose a provider and enter a key.")
        encrypted = encrypt_secret(self._secret(), key.strip())
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO api_keys (user_id, provider, ciphertext, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id, provider) DO UPDATE SET
                    ciphertext = excluded.ciphertext, updated_at = excluded.updated_at
                """,
                (user_id, provider.strip(), encrypted, iso()),
            )
            self._connection.commit()
        self.audit(user_id, self.preferred_workspace(user_id), "credential.saved", provider.strip())

    def api_keys(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT provider, ciphertext, updated_at FROM api_keys WHERE user_id = ? ORDER BY provider",
                (user_id,),
            ).fetchall()
        result = []
        for row in rows:
            try:
                plain = decrypt_secret(self._secret(), row["ciphertext"])
                masked = f"{'*' * max(0, min(8, len(plain) - 4))}{plain[-4:]}"
            except ValueError:
                masked = "unreadable"
            result.append({"provider": row["provider"], "masked": masked, "updated_at": row["updated_at"]})
        return result

    def delete_api_key(self, user_id: str, provider: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM api_keys WHERE user_id = ? AND provider = ?", (user_id, provider)
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def api_key_value(self, user_id: str, provider: str) -> str | None:
        """Decrypted API key for server-side execution (never exposed to clients)."""
        with self._lock:
            row = self._connection.execute(
                "SELECT ciphertext FROM api_keys WHERE user_id = ? AND provider = ?", (user_id, provider)
            ).fetchone()
        if row is None:
            return None
        try:
            return decrypt_secret(self._secret(), row["ciphertext"])
        except ValueError:
            return None

    def api_key_configured(self, user_id: str, provider: str) -> bool:
        with self._lock:
            row = self._connection.execute(
                "SELECT 1 FROM api_keys WHERE user_id = ? AND provider = ?", (user_id, provider)
            ).fetchone()
        return row is not None

    def add_workspace_tool(
        self,
        *,
        tool_id: str,
        owner_user_id: str,
        workspace_id: str,
        name: str,
        description: str,
        operation_tool_id: str,
        default_params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        now = iso()
        with self._lock:
            self._connection.execute(
                """
                INSERT INTO workspace_tools
                    (tool_id, owner_user_id, workspace_id, name, description,
                     operation_tool_id, default_params_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    tool_id,
                    owner_user_id,
                    workspace_id,
                    name.strip(),
                    description.strip(),
                    operation_tool_id,
                    json.dumps(default_params or {}, ensure_ascii=False),
                    now,
                ),
            )
            self._connection.commit()
        self.audit(owner_user_id, workspace_id, "tool.created", f"{tool_id}:{operation_tool_id}")
        return self.workspace_tool(tool_id) or {}

    def workspace_tool(self, tool_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._connection.execute(
                "SELECT * FROM workspace_tools WHERE tool_id = ?", (tool_id,)
            ).fetchone()
        if row is None:
            return None
        data = dict(row)
        try:
            data["default_params"] = json.loads(data.pop("default_params_json") or "{}")
        except json.JSONDecodeError:
            data["default_params"] = {}
        return data

    def workspace_tools(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM workspace_tools WHERE workspace_id = ? ORDER BY created_at DESC",
                (workspace_id,),
            ).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            try:
                data["default_params"] = json.loads(data.pop("default_params_json") or "{}")
            except json.JSONDecodeError:
                data["default_params"] = {}
            result.append(data)
        return result

    def workspace_tools_all(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM workspace_tools ORDER BY created_at"
            ).fetchall()
        result = []
        for row in rows:
            data = dict(row)
            try:
                data["default_params"] = json.loads(data.pop("default_params_json") or "{}")
            except json.JSONDecodeError:
                data["default_params"] = {}
            result.append(data)
        return result

    def delete_workspace_tool(self, tool_id: str, workspace_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM workspace_tools WHERE tool_id = ? AND workspace_id = ?",
                (tool_id, workspace_id),
            )
            self._connection.commit()
        return cursor.rowcount > 0

    # --- OpenAPI specifications (definition vs connection are separate states) ---

    @staticmethod
    def _decode_api_spec(row: Any) -> dict[str, Any]:
        data = dict(row)
        for json_key, out_key in (
            ("servers_json", "servers"),
            ("security_json", "security"),
            ("operations_json", "operations"),
            ("validation_json", "validation"),
        ):
            raw = data.pop(json_key, None)
            try:
                data[out_key] = json.loads(raw or ("[]" if out_key in ("servers", "operations") else "{}"))
            except json.JSONDecodeError:
                data[out_key] = [] if out_key in ("servers", "operations") else {}
        return data

    def create_api_spec(
        self,
        *,
        spec_id: str,
        workspace_id: str,
        owner_user_id: str,
        source: str,
        source_ref: str,
        spec_url: str,
        title: str,
        api_version: str = "",
        description: str = "",
        servers: list[dict[str, Any]] | None = None,
        security: dict[str, Any] | None = None,
        operations: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        """Insert or refresh a spec DEFINITION (never marks it connected).

        Re-importing the same (workspace, source, ref) refreshes the parsed
        definition in place (stable spec_id, so credentials survive); if the
        operations changed, connection state resets to 'imported'.
        """
        now = iso()
        operations_json = json.dumps(operations or [], ensure_ascii=False, default=str)
        with self._lock:
            existing = self._connection.execute(
                "SELECT * FROM api_specs WHERE workspace_id = ? AND source = ? AND source_ref = ?",
                (workspace_id, source, source_ref),
            ).fetchone()
            if existing is None:
                self._connection.execute(
                    """
                    INSERT INTO api_specs
                        (spec_id, workspace_id, owner_user_id, source, source_ref, spec_url,
                         title, api_version, description, servers_json, security_json,
                         operations_json, state, validation_json, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'imported', '{}', ?, ?)
                    """,
                    (
                        spec_id, workspace_id, owner_user_id, source, source_ref, spec_url,
                        title, api_version, description,
                        json.dumps(servers or [], ensure_ascii=False, default=str),
                        json.dumps(security or {}, ensure_ascii=False, default=str),
                        operations_json, now, now,
                    ),
                )
                stable_id = spec_id
            else:
                stable_id = str(existing["spec_id"])
                changed = existing["operations_json"] != operations_json
                self._connection.execute(
                    """
                    UPDATE api_specs SET spec_url = ?, title = ?, api_version = ?,
                        description = ?, servers_json = ?, security_json = ?,
                        operations_json = ?, updated_at = ?
                        {reset}
                    WHERE spec_id = ?
                    """.format(reset=", state = 'imported', validation_json = '{}'" if changed else ""),
                    (
                        spec_url, title, api_version, description,
                        json.dumps(servers or [], ensure_ascii=False, default=str),
                        json.dumps(security or {}, ensure_ascii=False, default=str),
                        operations_json, now, stable_id,
                    ),
                )
            self._connection.commit()
        self.audit(owner_user_id, workspace_id, "apispec.imported", f"{stable_id}:{source}:{source_ref}")
        return self.api_spec(stable_id, workspace_id) or {}

    def api_spec(self, spec_id: str, workspace_id: str | None = None) -> dict[str, Any] | None:
        with self._lock:
            if workspace_id:
                row = self._connection.execute(
                    "SELECT * FROM api_specs WHERE spec_id = ? AND workspace_id = ?", (spec_id, workspace_id)
                ).fetchone()
            else:
                row = self._connection.execute(
                    "SELECT * FROM api_specs WHERE spec_id = ?", (spec_id,)
                ).fetchone()
        return self._decode_api_spec(row) if row is not None else None

    def api_specs(self, workspace_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT * FROM api_specs WHERE workspace_id = ? ORDER BY updated_at DESC", (workspace_id,)
            ).fetchall()
        return [self._decode_api_spec(row) for row in rows]

    def api_specs_all(self) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute("SELECT * FROM api_specs ORDER BY created_at").fetchall()
        return [self._decode_api_spec(row) for row in rows]

    def update_api_spec_state(
        self, spec_id: str, workspace_id: str, state: str, validation: dict[str, Any]
    ) -> dict[str, Any] | None:
        with self._lock:
            cursor = self._connection.execute(
                "UPDATE api_specs SET state = ?, validation_json = ?, updated_at = ? "
                "WHERE spec_id = ? AND workspace_id = ?",
                (state, json.dumps(validation or {}, ensure_ascii=False, default=str), iso(), spec_id, workspace_id),
            )
            self._connection.commit()
        if cursor.rowcount == 0:
            return None
        return self.api_spec(spec_id, workspace_id)

    def delete_api_spec(self, spec_id: str, workspace_id: str) -> bool:
        with self._lock:
            cursor = self._connection.execute(
                "DELETE FROM api_specs WHERE spec_id = ? AND workspace_id = ?", (spec_id, workspace_id)
            )
            self._connection.commit()
        return cursor.rowcount > 0

    def workspace_export(self, user_id: str, workspace_id: str) -> dict[str, Any]:
        return {
            "version": 1,
            "exported_at": iso(),
            "workspace": self.workspace(workspace_id),
            "settings": self.settings(user_id),
            "favorites": self.favorites(user_id, workspace_id),
            "saved_tasks": self.saved_tasks(user_id, workspace_id),
            "workflows": self.workflows(user_id, workspace_id),
            "webhooks": self.webhooks(user_id, workspace_id),
            "scheduled_runs": self.scheduled_runs(user_id, workspace_id),
        }

    def workspace_import(self, user_id: str, workspace_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        counts = Counter()
        for favorite in payload.get("favorites", []):
            if favorite.get("tool_id"):
                self.save_favorite(
                    user_id,
                    workspace_id,
                    str(favorite["tool_id"]),
                    str(favorite.get("note", "")),
                    str(favorite.get("tags", "")),
                )
                counts["favorites"] += 1
        for saved in payload.get("saved_tasks", []):
            if saved.get("task_id"):
                self.save_task(user_id, workspace_id, str(saved["task_id"]), str(saved.get("title", "Saved task")))
                counts["saved_tasks"] += 1
        for workflow in payload.get("workflows", []):
            if workflow.get("task"):
                self.save_workflow(
                    user_id,
                    workspace_id,
                    str(workflow.get("name", "Imported workflow")),
                    str(workflow["task"]),
                    workflow.get("document_id"),
                    workflow.get("plan") if isinstance(workflow.get("plan"), dict) else {},
                )
                counts["workflows"] += 1
        return {"imported": dict(counts)}


class RateLimiter:
    def __init__(self, limit: int = 180, window_seconds: int = 60) -> None:
        self.limit = max(1, limit)
        self.window_seconds = max(1, window_seconds)
        self._hits: dict[str, list[float]] = defaultdict(list)
        self._lock = threading.Lock()

    def check(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            hits = [stamp for stamp in self._hits[key] if now - stamp < self.window_seconds]
            if len(hits) >= self.limit:
                self._hits[key] = hits
                return False, max(1, int(self.window_seconds - (now - hits[0])))
            hits.append(now)
            self._hits[key] = hits
            return True, 0


def task_summary(row: dict[str, Any]) -> dict[str, Any]:
    payload = row.get("result_json") or row.get("result") or {}
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            payload = {}
    steps = ((payload.get("plan") or {}).get("steps") or []) if isinstance(payload, dict) else []
    capabilities = sorted({str(step.get("capability")) for step in steps if step.get("capability")})
    tools = sorted({str(step.get("tool_id")) for step in steps if step.get("tool_id")})
    return {
        "task_id": row.get("task_id"),
        "task": row.get("task"),
        "status": row.get("status"),
        "created_at": row.get("created_at"),
        "capabilities": capabilities,
        "tools": tools,
        "duration_ms": float((payload.get("metrics") or {}).get("total_ms") or payload.get("duration_ms") or 0)
        if isinstance(payload, dict)
        else 0.0,
    }


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    index = min(len(ordered) - 1, max(0, round((len(ordered) - 1) * fraction)))
    return round(ordered[index], 1)


def _result_payload(row: dict[str, Any]) -> dict[str, Any]:
    payload = row.get("result_json") or row.get("result") or {}
    if isinstance(payload, str):
        try:
            payload = json.loads(payload)
        except json.JSONDecodeError:
            payload = {}
    return payload if isinstance(payload, dict) else {}


def analytics_payload(
    rows: list[dict[str, Any]],
    providers: list[dict[str, Any]],
    tool_providers: dict[str, str] | None = None,
) -> dict[str, Any]:
    summaries = [task_summary(row) for row in rows]
    total = len(summaries)
    completed = sum(1 for item in summaries if item["status"] == "completed")
    durations = [item["duration_ms"] for item in summaries if item["duration_ms"]]
    by_day: dict[str, int] = {}
    tool_counts: Counter[str] = Counter()
    capability_counts: Counter[str] = Counter()
    failures = 0
    provider_calls: Counter[str] = Counter()
    provider_failures: Counter[str] = Counter()
    provider_latencies: dict[str, list[float]] = defaultdict(list)
    mapping = tool_providers or {}
    for row in rows:
        payload = _result_payload(row)
        steps = ((payload.get("plan") or {}).get("steps") or []) if payload else []
        for step in steps:
            provider_id = mapping.get(str(step.get("tool_id") or ""))
            if not provider_id:
                continue
            provider_calls[provider_id] += 1
            latency = float(step.get("latency_ms") or 0)
            if latency:
                provider_latencies[provider_id].append(latency)
            if step.get("status") not in {"completed", "substituted"}:
                provider_failures[provider_id] += 1
    for item in summaries:
        day = str(item["created_at"] or "")[:10]
        if day:
            by_day[day] = by_day.get(day, 0) + 1
        for tool in item["tools"]:
            tool_counts[tool] += 1
        for capability in item["capabilities"]:
            capability_counts[capability] += 1
        if item["status"] != "completed":
            failures += 1
    days = sorted(by_day)[-14:]
    provider_rows = []
    for item in providers:
        provider_id = str(item.get("provider_id") or "")
        calls = int(item.get("calls", 0) or 0)
        failures_for_provider = int(provider_failures.get(provider_id, 0))
        observed = provider_calls.get(provider_id, 0) or calls
        latencies = provider_latencies.get(provider_id, [])
        success_ratio = 1.0 - failures_for_provider / observed if observed else 1.0
        provider_rows.append(
            {
                "provider_id": item.get("provider_id"),
                "tool_name": item.get("tool_name"),
                "trust": item.get("trust", 0.5),
                "calls": item.get("calls", 0),
                "probes": item.get("probes", 0),
                "contradictions": item.get("contradictions", 0),
                "status": "paused" if item.get("demoted") else "healthy",
                "uptime": round(max(0.0, min(1.0, success_ratio)), 3),
                "error_rate": round(1.0 - max(0.0, min(1.0, success_ratio)), 3),
                "latency_p50_ms": _percentile(latencies, 0.5),
                "latency_p95_ms": _percentile(latencies, 0.95),
            }
        )
    return {
        "totals": {
            "tasks": total,
            "completed": completed,
            "failed": failures,
            "success_rate": round(completed / total, 3) if total else 0.0,
            "average_latency_ms": round(sum(durations) / len(durations), 1) if durations else 0.0,
            "latency_p95_ms": _percentile(durations, 0.95),
        },
        "by_day": [{"date": day, "tasks": by_day[day]} for day in days],
        "top_tools": [{"tool_id": tool, "tasks": count} for tool, count in tool_counts.most_common(8)],
        "top_capabilities": [
            {"capability": capability, "tasks": count} for capability, count in capability_counts.most_common(8)
        ],
        "providers": provider_rows,
    }
