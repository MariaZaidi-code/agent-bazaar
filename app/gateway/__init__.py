"""AgentBazaar Gateway integration (WebSocket workers + REST delegation).

Adapted from the upstream Agent-Bazaar Gateway Protocol v1 worker SDKs
(MIT, Copyright (c) 2026 AgentBazaar — see integrations/UPSTREAM.md):
envelope protocol, hello/identify/ready handshake, heartbeat, job dispatch
with streaming chunks/progress/questions, direct messages, presence.
Server-owned additions: token registration, job timeouts/cancellation,
capacity admission, message/memory persistence, SSE event fan-out for the
frontend. Crypto pricing/identity fields from upstream are not used.
"""

from __future__ import annotations
