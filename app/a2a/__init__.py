"""Agent-to-Agent (A2A) primitives + in-process Broker (Phase 8).

AgentBazaar's existing `AgentRegistry` (8 in-process handlers) and `MessageBus`
(pub/sub) are preserved. This package adds a minimal, dependency-free A2A
message model and a `Broker` that routes A2A tasks to registered agents,
broadcasts events, keeps history, and reports health. It is **not** a claim of
full external A2A protocol compliance; transport is Phase 9 (HTTP/JSON-RPC).
No external broker service is required. Nothing here writes to KG.
"""

from .broker import Broker
from .messages import A2AArtifact, A2AMessage, A2ATask

__all__ = ["A2AArtifact", "A2AMessage", "A2ATask", "Broker"]
