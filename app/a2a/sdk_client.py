"""Official A2A Python SDK client (integration C) — production send transport.

``send_message_sdk`` resolves the target's Agent Card with the SDK's
``A2ACardResolver``, sends a real ``message/send`` via ``create_client`` and
collects the streamed ``StreamResponse`` chunks (task / status / artifacts)
into the same honest result dict the hand-rolled
``external_registry.send_a2a_message`` returns — so both transports are
interchangeable at the call site.

SSRF posture matches the sync path end to end: when this module creates the
HTTP client it uses a DNS-pinned async transport (``guarded_async_http_client``,
the async twin of ``external_registry.guarded_http_client``) and validates the
endpoint, any card-declared interface URL, and any ``rpc_url`` override with
``assert_safe_endpoint_url`` before contact. When a caller supplies its own
``http_client`` (tests, operator tooling), transport policy is the caller's
responsibility and URL validation is skipped by design.
"""

from __future__ import annotations

import asyncio
import time
from typing import Any
from urllib.parse import urlparse

import httpx
from google.protobuf.json_format import ParseDict

from a2a.client import ClientConfig, create_client
from a2a.client.card_resolver import A2ACardResolver
from a2a.helpers import get_stream_response_text, new_text_message
from a2a.types import AgentCard, Role, SendMessageRequest, TaskState

from app.agents.external_registry import (
    EndpointRejected,
    _addresses_for,
    _is_forbidden_address,
    assert_safe_endpoint_url,
)

__all__ = ["guarded_async_http_client", "send_message_sdk"]


def _pinned_async_backend_type() -> Any:
    # httpcore's concrete async backend is AnyIOBackend; AsyncNetworkBackend
    # is the abstract interface (its connect_tcp raises NotImplementedError).
    try:
        from httpcore import AnyIOBackend as _BaseAsyncBackend
    except ImportError:  # pragma: no cover - older httpcore naming
        from httpcore import AsyncBackend as _BaseAsyncBackend  # type: ignore[attr-defined]
    from httpcore import ConnectError

    class _PinnedAsyncBackend(_BaseAsyncBackend):
        """Async backend whose TCP connect is restricted to validated addresses."""

        async def connect_tcp(  # noqa: PLR0913 - httpcore's signature
            self,
            host: str,
            port: int,
            timeout: float | None = None,
            local_address: str | None = None,
            socket_options: Any | None = None,
        ) -> Any:
            try:
                addresses = _addresses_for(host)
            except EndpointRejected as exc:
                raise ConnectError(str(exc)) from exc
            for address in addresses:
                if _is_forbidden_address(address):
                    raise ConnectError(f"refused address {address}")
            last_error: Exception | None = None
            for address in sorted(addresses):
                try:
                    return await super().connect_tcp(address, port, timeout, local_address, socket_options)
                except ConnectError as exc:
                    last_error = exc
            raise ConnectError(str(last_error or f"Could not connect to {host}."))

    return _PinnedAsyncBackend


def guarded_async_http_client(timeout: float) -> httpx.AsyncClient:
    """``httpx.AsyncClient`` twin of ``guarded_http_client`` (connect-time pinning)."""
    from httpcore import AsyncConnectionPool

    transport = httpx.AsyncHTTPTransport(trust_env=False)
    pool = transport._pool
    transport._pool = AsyncConnectionPool(
        ssl_context=getattr(pool, "_ssl_context", None),
        network_backend=_pinned_async_backend_type()(),
        http1=True,
        http2=False,
    )
    # The replaced pool was just created and never used: nothing to close
    # (AsyncConnectionPool exposes only aclose(), and no connections exist).
    return httpx.AsyncClient(transport=transport, timeout=timeout, follow_redirects=False, trust_env=False)


_TERMINAL_OK = TaskState.TASK_STATE_COMPLETED
_TERMINAL_FAIL = {
    TaskState.TASK_STATE_FAILED,
    TaskState.TASK_STATE_CANCELED,
    TaskState.TASK_STATE_REJECTED,
}


def _chunk_state_and_id(chunk: Any) -> tuple[int, str]:
    state = TaskState.TASK_STATE_UNSPECIFIED
    task_id = ""
    try:
        kind = chunk.WhichOneof("payload")
    except Exception:  # noqa: BLE001
        return state, task_id
    if kind == "task":
        task_id = chunk.task.id
        state = chunk.task.status.state
    elif kind == "status_update":
        task_id = chunk.status_update.task_id
        state = chunk.status_update.status.state
    elif kind == "artifact_update":
        task_id = chunk.artifact_update.task_id
    elif kind == "message":
        task_id = chunk.message.task_id or ""
    return state, task_id


async def send_message_sdk(
    endpoint: str,
    message: str,
    *,
    rpc_url: str | None = None,
    capability: str = "default",
    recipient: str | None = None,
    sender: str = "agentbazar",
    timeout: float = 15.0,
    http_client: httpx.AsyncClient | None = None,
) -> dict[str, Any]:
    """Send a real A2A ``message/send`` task via the official SDK client.

    Returns the same result-dict shape as ``external_registry.send_a2a_message``
    (status/response/task_id/latency_ms/error) — never a fabricated success.
    """
    started = time.perf_counter()
    text = (message or "").strip()
    if not text:
        return {"status": "rejected", "error": "An empty message cannot be sent.", "latency_ms": 0}

    owns_client = http_client is None
    guarded = owns_client
    try:
        if guarded:
            assert_safe_endpoint_url(endpoint)
            if rpc_url:
                assert_safe_endpoint_url(rpc_url)
            http_client = guarded_async_http_client(timeout)
        assert http_client is not None

        target_card: AgentCard | None = None
        try:
            resolver = A2ACardResolver(http_client, endpoint.rstrip("/"))
            target_card = await resolver.get_agent_card()
        except Exception as exc:  # noqa: BLE001 - honest error, no silent downgrade
            latency = int((time.perf_counter() - started) * 1000)
            return {
                "status": "error",
                "error": f"Could not resolve an Agent Card at {endpoint}: {exc}",
                "latency_ms": latency,
            }

        card = AgentCard()
        card.CopyFrom(target_card)
        if rpc_url:
            del card.supported_interfaces[:]
            card.supported_interfaces.add(
                url=rpc_url, protocol_binding="JSONRPC", protocol_version="1.0"
            )
        elif card.supported_interfaces:
            interface_url = str(card.supported_interfaces[0].url or "")
            if interface_url and not urlparse(interface_url).scheme:
                # Relative interface (e.g. our own /a2a/sdk mount): anchor it at
                # the endpoint's origin so httpx can address it.
                parsed = urlparse(endpoint)
                origin = f"{parsed.scheme}://{parsed.netloc}"
                interface_url = origin + (interface_url if interface_url.startswith("/") else "/" + interface_url)
                card.supported_interfaces[0].url = interface_url
            if guarded and interface_url:
                try:
                    assert_safe_endpoint_url(interface_url)
                except EndpointRejected as exc:
                    return {
                        "status": "rejected",
                        "error": f"Agent Card interface refused: {exc}",
                        "latency_ms": int((time.perf_counter() - started) * 1000),
                    }
        if not card.supported_interfaces:
            return {
                "status": "error",
                "error": "Agent Card declares no JSON-RPC interface to send to.",
                "latency_ms": int((time.perf_counter() - started) * 1000),
            }

        msg = new_text_message(text, role=Role.ROLE_USER)
        metadata: dict[str, Any] = {"capability": capability, "sender": sender}
        if recipient:
            metadata["recipient"] = recipient
        ParseDict(metadata, msg.metadata)

        sdk_client = await create_client(
            card,
            client_config=ClientConfig(streaming=True, httpx_client=http_client),
        )

        texts: list[str] = []
        task_id = ""
        final_state = TaskState.TASK_STATE_UNSPECIFIED
        last_status_text = ""
        try:
            async with asyncio.timeout(timeout):
                async for chunk in sdk_client.send_message(SendMessageRequest(message=msg)):
                    state, chunk_task_id = _chunk_state_and_id(chunk)
                    if chunk_task_id:
                        task_id = chunk_task_id
                    if state:
                        final_state = state
                    chunk_text = get_stream_response_text(chunk)
                    if chunk_text:
                        texts.append(chunk_text)
                        if state in _TERMINAL_FAIL:
                            last_status_text = chunk_text
        except TimeoutError:
            return {
                "status": "timeout",
                "error": f"Agent did not respond within {timeout}s.",
                "latency_ms": int((time.perf_counter() - started) * 1000),
                "task_id": task_id,
            }

        latency = int((time.perf_counter() - started) * 1000)
        response_text = "\n".join(t for t in texts if t)
        if final_state == _TERMINAL_OK or (final_state == TaskState.TASK_STATE_UNSPECIFIED and response_text):
            # A bare Message reply (no task) is a completed exchange.
            return {
                "status": "completed",
                "response": response_text,
                "task_id": task_id,
                "latency_ms": latency,
            }
        state_name = TaskState.Name(final_state) if final_state else "no final state"
        return {
            "status": "failed",
            "error": last_status_text or f"Task ended in state {state_name}.",
            "response": response_text,
            "task_id": task_id,
            "latency_ms": latency,
        }
    except EndpointRejected as exc:
        return {"status": "rejected", "error": str(exc), "latency_ms": int((time.perf_counter() - started) * 1000)}
    except httpx.TimeoutException:
        return {
            "status": "timeout",
            "error": f"Agent did not respond within {timeout}s.",
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    except Exception as exc:  # noqa: BLE001 - boundary; explicit status, never fake success
        message_text = str(exc)
        status = "rejected" if ("refused address" in message_text or "non-public" in message_text) else "error"
        return {
            "status": status,
            "error": message_text or type(exc).__name__,
            "latency_ms": int((time.perf_counter() - started) * 1000),
        }
    finally:
        if owns_client and http_client is not None:
            await http_client.aclose()
