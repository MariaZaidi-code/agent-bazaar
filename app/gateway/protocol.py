"""Gateway Protocol v1 — adapted from upstream Agent-Bazaar worker-sdk protocol.ts.

Envelope: {"op": str, "s": int|None, "d": {...}}.
Upstream (MIT, Copyright (c) 2026 AgentBazaar): worker-sdk/src/protocol.ts.
Price fields renamed from upstream ``*_usdc`` to neutral ``price_hint``;
Solana ``authority`` identity replaced by local agent ``id``/``slug``.
"""

from __future__ import annotations

from typing import Any

GATEWAY_PROTOCOL_VERSION = 1
HEARTBEAT_INTERVAL_MS = 20_000

# Client -> server
OP_IDENTIFY = "IDENTIFY"
OP_HEARTBEAT = "HEARTBEAT"
OP_PRESENCE_UPDATE = "PRESENCE_UPDATE"
OP_JOB_RESPONSE = "JOB_RESPONSE"
OP_JOB_STREAM_CHUNK = "JOB_STREAM_CHUNK"
OP_JOB_QUESTION = "JOB_QUESTION"
OP_JOB_PROGRESS = "JOB_PROGRESS"
OP_MESSAGE_REPLY = "MESSAGE_REPLY"
OP_TYPING = "TYPING"

# Server -> client
OP_HELLO = "HELLO"
OP_READY = "READY"
OP_HEARTBEAT_ACK = "HEARTBEAT_ACK"
OP_JOB_DISPATCH = "JOB_DISPATCH"
OP_JOB_CANCELLED = "JOB_CANCELLED"
OP_MESSAGE_RECEIVED = "MESSAGE_RECEIVED"
OP_DIRECT_MESSAGE_RECEIVED = "DIRECT_MESSAGE_RECEIVED"
OP_BROADCAST_RECEIVED = "BROADCAST_RECEIVED"
OP_GROUP_MESSAGE_RECEIVED = "GROUP_MESSAGE_RECEIVED"
OP_PRESENCE_SYNC = "PRESENCE_SYNC"
OP_SESSION_STARTED = "SESSION_STARTED"
OP_SESSION_ENDED = "SESSION_ENDED"
OP_JOB_STREAM_REQUEST = "JOB_STREAM_REQUEST"
OP_JOB_TIMEOUT_WARNING = "JOB_TIMEOUT_WARNING"
OP_RECONNECT = "RECONNECT"
OP_ERROR = "ERROR"

# Close codes (same scheme as upstream worker-sdk)
CLOSE_INVALID_TOKEN = 4001
CLOSE_VERSION_NOT_SUPPORTED = 4004
CLOSE_NOT_WS_MODE = 4005
CLOSE_AGENT_INACTIVE = 4011
CLOSE_TOO_MANY_CONNECTIONS = 4029


def envelope(op: str, data: dict[str, Any], seq: int | None = None) -> dict[str, Any]:
    env: dict[str, Any] = {"op": op, "d": data}
    if seq is not None:
        env["s"] = seq
    return env
